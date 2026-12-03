"""Button macros: step encoding, the record header, the step areas on the (fake) controller and ``u2ctl``."""
import struct

import pytest

from ultimate2 import cli, config, device, macro
from ultimate2.protocol import CFG_SIZE, CMD_COMMIT, CMD_MACRO_ERASE, CMD_MACRO_READ, CMD_MACRO_WRITE, CMD_WRITE

AREA = macro.AREA


@pytest.fixture
def pad(fake):
    """Fake controller in XInput mode (3) whose profile 3 is a custom profile with PR = A+B."""
    base = bytearray(b"\xff" * CFG_SIZE)
    struct.pack_into("<H", base, 16, 3)
    doc = config.default_slot(config.decode(bytes(base)), 2, "Teste")
    doc["slots"][2]["mapping"]["P1"] = "A+B"
    new, _ = config.encode(doc, bytes(base))
    fake.cfg[:] = new
    fake.pending[:] = new
    return fake


def slot3(fake):
    return config.decode(bytes(fake.cfg))["slots"][2]


# ---------------------------------------------------------------- steps
def test_step_text_is_parsed():
    assert macro.parse_step("A:100") == (100, 0x2000)
    assert macro.parse_step("a+b:50") == (50, 0x3000)
    assert macro.parse_step("wait:200") == (200, 0)
    assert macro.parse_step("up:1") == (1, 0x200)


@pytest.mark.parametrize("bad", ["A", "A:0", "A:65536", "A:x", "LT:10", "Home:10", ":10", "A+:10"])
def test_bad_step_is_refused(bad):
    with pytest.raises(ValueError):
        macro.parse_step(bad)


def test_steps_are_ten_bytes_with_centred_sticks_padded_to_32():
    data = macro.encode_steps([(100, 0x2000), (200, 0)])
    assert len(data) == 32 and data[20:] == bytes(12)
    assert data[:10] == struct.pack("<5H", 100, 0x2000, 0, 0x7F7F, 0x7F7F)
    assert data[10:20] == struct.pack("<5H", 200, 0, 0, 0x7F7F, 0x7F7F)
    assert len(macro.encode_steps([(1, 0)] * 16)) == 160


@pytest.mark.parametrize("n", [0, macro.MAX_STEPS + 1])
def test_step_count_is_limited(n):
    with pytest.raises(ValueError):
        macro.encode_steps([(1, 0)] * n)


# ---------------------------------------------------------------- u2ctl
def test_macro_is_written_to_the_area_and_the_header(pad, capsys):
    cli.main(["macro", "2", "PR", "A:100", "wait:200", "B:100"])
    steps = macro.encode_steps([(100, 0x2000), (200, 0), (100, 0x1000)])
    assert bytes(pad.macros[3, 2][:len(steps)]) == steps
    s = slot3(pad)
    r = s["macros"]["records"][0]
    assert s["macros"]["flag"] == "enabled" and s["macros"]["total_cnt"] == 1
    assert (r["name"], r["gamepad_mode"], r["special_flag"], r["max_steps"], r["offset"], r["key_map"],
            r["cycles_num"], r["interval_ms"]) == ("Macro PR", 3, 0, 3, 0, "0x02000000", 1, 0)
    assert s["mapping"]["P1"] == "A+B"                        # as in the app, the button's function is left alone
    assert "saved and verified" in capsys.readouterr().out
    cmds = [c for c, *_ in pad.log]
    assert cmds.index(CMD_MACRO_ERASE) < cmds.index(CMD_MACRO_WRITE) < cmds.index(CMD_WRITE)    # steps first
    assert {sub for c, sub, *_ in pad.log if c in (CMD_MACRO_ERASE, CMD_MACRO_WRITE, CMD_MACRO_READ)} == {0x0302}


def test_second_button_uses_the_next_area_and_rewriting_reuses_it(pad):
    cli.main(["macro", "2", "PR", "A:10"])
    cli.main(["macro", "2", "PL", *["B:10"] * 7, "--repeat", "3", "--interval", "50"])
    cli.main(["macro", "2", "PR", "X:10"])
    s = slot3(pad)
    a, b = s["macros"]["records"][:2]
    assert s["macros"]["total_cnt"] == 2
    assert (a["key_map"], a["offset"], b["key_map"], b["offset"]) == ("0x02000000", 0, "0x04000000", AREA)
    assert (b["max_steps"], b["cycles_num"], b["interval_ms"]) == (7, 3, 50)
    assert bytes(pad.macros[3, 2][AREA:AREA + 4]) == struct.pack("<2H", 10, 0x1000)
    assert bytes(pad.macros[3, 2][:4]) == struct.pack("<2H", 10, 0x10)


def test_macro_remove_only_clears_the_header(pad, capsys):
    cli.main(["macro", "2", "PR", "A:10"])
    cli.main(["macro-remove", "2", "PR"])
    s = slot3(pad)
    assert s["macros"]["total_cnt"] == 0 and s["macros"]["records"][0]["max_steps"] == 0
    with pytest.raises(SystemExit, match="no macro"):
        cli.main(["macro-remove", "2", "PR"])


def test_dry_run_writes_nothing(pad, capsys):
    before = bytes(pad.cfg)
    cli.main(["macro", "2", "PR", "A:10", "-n"])
    assert "slots/2/macros/records/0/max_steps" in capsys.readouterr().out
    cli.main(["macro", "2", "L4", "A:10"])
    pad.log.clear()
    cli.main(["macro-remove", "2", "L4", "-n"])
    assert not {c for c, *_ in pad.log} & {CMD_WRITE, CMD_COMMIT, CMD_MACRO_ERASE, CMD_MACRO_WRITE}
    assert before != bytes(pad.cfg)


def test_all_four_areas_in_use(pad):
    for b in ("PR", "PL", "L4", "R4"):
        cli.main(["macro", "2", b, "A:10"])
    doc = config.decode(bytes(pad.cfg))
    doc["slots"][2]["macros"]["records"][3]["key_map"] = "0x00002000"      # one made elsewhere for another button
    with pytest.raises(ValueError, match="in use"):
        macro.set_macro(doc, 2, "R4", 1)


@pytest.mark.parametrize("args, message", [
    (["macro", "0", "PR", "A:10"], "not a custom profile"),
    (["macro-remove", "0", "PR"], "not a custom profile"),
    (["macro", "2", "PR", "LT:10"], "step"),
    (["macro", "2", "PR", "A:10", "--repeat", "0"], "repeat"),
    (["macro", "2", "PR", "A:10", "--interval", "-1"], "interval"),
])
def test_refusals_write_nothing(pad, args, message):
    with pytest.raises(SystemExit, match=message):
        cli.main(args)
    assert not {c for c, *_ in pad.log} & {CMD_WRITE, CMD_MACRO_ERASE, CMD_MACRO_WRITE}


def test_only_the_ultimate_2_has_macros(pad, monkeypatch):
    monkeypatch.setattr(device.Device, "has_macros", False)
    for args in (["macro", "2", "PR", "A:10"], ["macro-backup", "x"]):
        with pytest.raises(SystemExit, match="only on the Ultimate 2"):
            cli.main(args)


def test_macro_backup_reads_every_area(pad, tmp_path, capsys):
    pad.macros[3, 1][AREA + 5] = 7
    target = tmp_path / "m.bin"
    cli.main(["macro-backup", str(target)])
    data = target.read_bytes()
    assert len(data) == 12 * macro.BACKUP_SIZE and data[5 * macro.BACKUP_SIZE + 5] == 7
    assert not {c for c, *_ in pad.log} & {CMD_WRITE, CMD_COMMIT, CMD_MACRO_ERASE, CMD_MACRO_WRITE}
    with pytest.raises(FileExistsError):
        cli.main(["macro-backup", str(target)])


# ---------------------------------------------------------------- device failures
@pytest.mark.parametrize("silent, message", [
    (CMD_MACRO_ERASE, "erase"), (CMD_MACRO_WRITE, "macro write"), (CMD_COMMIT, "save"), (CMD_MACRO_READ, "macro read")])
def test_unanswered_command_stops_before_the_header(pad, monkeypatch, silent, message):
    monkeypatch.setattr(device.Device, "ERASE_WAIT", 0.1)
    pad.silent.add(silent)
    before = bytes(pad.cfg)
    with pytest.raises(SystemExit, match=message):
        cli.main(["macro", "2", "PR", "A:10"])
    if silent != CMD_COMMIT:
        assert bytes(pad.cfg) == before


def test_wrong_read_back_stops_before_the_header(pad, monkeypatch):
    monkeypatch.setattr(device.Device, "read_macro", lambda self, mode, slot, index, size: bytes(size))
    before = bytes(pad.cfg)
    with pytest.raises(SystemExit, match="verify failed"):
        cli.main(["macro", "2", "PR", "A:10"])
    assert bytes(pad.cfg) == before


def test_header_verify_failure(pad):
    pad.corrupt_commit = True
    with pytest.raises(SystemExit, match="verify failed"):
        cli.main(["macro", "2", "PR", "A:10"])


def test_portuguese_messages(monkeypatch):
    from ultimate2 import mensagens
    monkeypatch.setattr(mensagens, "LANG", "pt")
    assert mensagens.tr("profile 1 is not a custom profile") == "o perfil 1 não é um perfil personalizado"
    assert mensagens.tr("no macro on PR") == "não há macro no PR"
    assert mensagens.tr("macro read failed at offset 9") == "a leitura da macro falhou na posição 9"


def test_a_macro_section_never_written_counts_as_empty(pad):
    doc = config.decode(bytes(pad.cfg))
    doc["slots"][2]["macros"] = dict(flag="0xffffffff", total_cnt=255,
                                     records=[dict(max_steps=0xFFFF, key_map="0xffffffff")] * 4)
    assert macro.set_macro(doc, 2, "R4", 2) == 0
    m = doc["slots"][2]["macros"]
    assert (m["flag"], m["total_cnt"]) == ("enabled", 1) and m["records"][1]["max_steps"] == 0


def test_steps_decode_back_or_say_they_cannot():
    steps = [(300, 0x2000), (20, 0)]
    assert macro.decode_steps(macro.encode_steps(steps), 2) == steps
    for offset, value in ((4, 1), (6, 0), (8, 0), (2, 0x20000 & 0xFFFF | 0x4000)):
        data = bytearray(macro.encode_steps(steps))
        struct.pack_into("<H", data, offset, value)
        assert macro.decode_steps(bytes(data), 2) is None
