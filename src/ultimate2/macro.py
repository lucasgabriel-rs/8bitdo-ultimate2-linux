"""Button macros of the Ultimate 2: a short header in the config record plus the steps in their own area.

Read from *8BitDo Ultimate Software V2* 1.38 (see ``docs/PROTOCOL.md``). Each profile (and gamepad mode) has four
areas of :data:`AREA` bytes, outside the config record, so ``u2ctl backup`` does not hold them.
"""
import struct

from . import config

AREA = 4096              # bytes of one macro's steps; macro i starts at i * AREA
BACKUP_SIZE = 4090       # what is read of each area: 409 steps, the size of the app's buffer
MAX_STEPS = 200          # the app's limit
CENTRE = 0x7F7F          # a stick at rest (one byte per axis)
FOREVER = 0xFFFFFFFF     # repeat count of a macro that loops until its button is pressed again
TURBO_MS = 50            # a turbo press and the gap after it: ten presses a second
# the buttons that can start a macro, by the names printed on the controller
TRIGGERS = {"PR": config.BUTTONS[18], "PL": config.BUTTONS[19], "L4": config.BUTTONS[20], "R4": config.BUTTONS[21]}
CODES = {name: code for code, name in config.KEYCODES.items()}
# what a step can press; LT and RT are left out until their encoding is confirmed
STEP_KEYS = {n.lower(): bit for n, bit in config.COMBO_KEYS.items() if n not in ("LT", "RT")}


def parse_step(text):
    """``"A+B:100"`` -> ``(milliseconds, key bits)``; ``"wait:200"`` presses nothing."""
    names, sep, ms = text.partition(":")
    keys = [] if names.lower() == "wait" else names.lower().split("+")
    if not sep or not ms.isdigit() or not 0 < int(ms) <= 0xFFFF or not all(k in STEP_KEYS for k in keys):
        raise ValueError(f"bad step {text!r}")
    bits = 0
    for k in keys:
        bits |= STEP_KEYS[k]
    return int(ms), bits


def encode_steps(steps):
    """10 bytes per step (time, keys, triggers, left stick, right stick), zero-padded to a multiple of 32."""
    if not 0 < len(steps) <= MAX_STEPS:
        raise ValueError(f"a macro takes 1 to {MAX_STEPS} steps")
    data = b"".join(struct.pack("<5H", ms, keys, 0, CENTRE, CENTRE) for ms, keys in steps)
    return data + bytes(-len(data) % 32)


def decode_steps(data, count):
    """``[(ms, keys)]`` of ``count`` steps, or ``None`` if they use what this tool cannot write back (triggers,
    sticks, other keys)."""
    allowed = sum(STEP_KEYS.values())
    steps = []
    for i in range(count):
        ms, keys, trigger, left, right = struct.unpack_from("<5H", data, 10 * i)
        if trigger or left != CENTRE or right != CENTRE or keys & ~allowed:
            return None
        steps.append((ms, keys))
    return steps


def _records(doc, slot):
    """``(slot dict, its four records)``; a macro section never written counts as empty."""
    s = doc["slots"][slot]
    if s["flag"] != "enabled":
        raise ValueError(f"profile {slot + 1} is not a custom profile")
    if s["macros"]["flag"] == "enabled":
        return s, s["macros"]["records"]
    return s, [_empty(0) for _ in range(4)]


def _empty(mode):
    return dict(name="", gamepad_mode=mode, special_flag=0, max_steps=0, offset=0, key_map="0x00000000",
                cycles_num=0, interval_ms=0)


def turbo_keys(function):
    """Key bits a turbo can repeat for a button function ("A", "A+B"), or ``None``."""
    names = function.lower().split("+")
    if not all(n in STEP_KEYS for n in names):
        return None
    return sum(STEP_KEYS[n] for n in set(names))


def turbo_steps(keys):
    """The two steps of a turbo: press, release."""
    return [(TURBO_MS, keys), (TURBO_MS, 0)]


def is_turbo(record):
    return bool(record) and record["name"].startswith("Turbo ") and record["cycles_num"] == FOREVER


def _find(records, button):
    code = f"0x{CODES[TRIGGERS[button]]:08x}"
    return code, next((i for i, r in enumerate(records) if r["max_steps"] and r["key_map"] == code), None)


def _store(s, records):
    s["macros"] = dict(flag="enabled", total_cnt=sum(1 for r in records if r["max_steps"]), records=records)


def set_macro(doc, slot, button, steps, repeat=1, interval=0, name=None):
    """Point ``button`` of profile ``slot`` at a macro of ``steps`` steps; returns the area (0-3) for them.

    Like the app's macro header builder, the button's own function (``mapping``) is not touched."""
    if not 0 < repeat <= 0xFFFFFFFF:
        raise ValueError("repeat must be 1 or more")
    if not 0 <= interval <= 0xFFFFFFFF:
        raise ValueError("interval cannot be negative")
    s, records = _records(doc, slot)
    code, index = _find(records, button)
    if index is None:
        index = next((i for i, r in enumerate(records) if not r["max_steps"]), None)
    if index is None:
        raise ValueError("all four macros of this profile are in use")
    records[index] = dict(name=name or f"Macro {button}", gamepad_mode=doc["gamepad_mode"], special_flag=0, max_steps=steps,
                          offset=index * AREA, key_map=code, cycles_num=repeat, interval_ms=interval)
    _store(s, records)
    return index


def remove_macro(doc, slot, button):
    """Drop the macro of ``button`` from the header (its steps stay in their area, unused)."""
    s, records = _records(doc, slot)
    index = _find(records, button)[1]
    if index is None:
        raise ValueError(f"no macro on {button}")
    records[index] = _empty(doc["gamepad_mode"])
    _store(s, records)
