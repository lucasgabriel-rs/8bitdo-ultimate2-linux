"""The Turbo switch of the Buttons page: a repeating macro that presses the button's own function."""
import struct

import pytest

from ultimate2 import config, macro, models

from ultimate2.gui import theme, widgets

from .conftest import cfg_with, click, pump, walk

PL = "0x04000000"


@pytest.fixture
def tapp(mk):
    """App with profile 1 enabled, PL = A, the PL button selected on the Buttons page."""
    a = mk(cfg_with(0, lambda s: s["mapping"].update(P2="A"), mode=3))
    a.show("buttons")
    a.select_button("P2")
    return a


def turn(app, on):
    app.turbo_mode.set("auto" if on else "off")
    pump(app, lambda: not app.busy and app._turbo_job is None)


def records(app):
    return [r for r in config.decode(app.base)["slots"][0]["macros"]["records"] if r["max_steps"]]


def test_switch_shows_only_on_extra_buttons_of_models_with_macros(tapp):
    assert tapp.turbo_row.winfo_manager() == "pack"
    tapp.select_button("A")
    assert tapp.turbo_row.winfo_manager() == ""
    tapp.model = models.ULTIMATE_BT
    try:
        tapp.select_button("P2")
        assert tapp.turbo_row.winfo_manager() == ""
    finally:
        tapp.model = models.ULTIMATE2


def test_on_writes_a_repeating_macro_of_the_button_function(tapp, fake):
    turn(tapp, True)
    [r] = records(tapp)
    assert (r["name"], r["key_map"], r["max_steps"], r["cycles_num"]) == ("Turbo PL", PL, 2, macro.FOREVER)
    assert bytes(fake.macros[3, 0][:20]) == macro.encode_steps([(50, 0x2000), (50, 0)])[:20]
    assert records(tapp)[0] and config.decode(tapp.base)["slots"][0]["mapping"]["P2"] == "A"
    assert tapp.turbo_mode.get() == "auto" and "turbo" in tapp.map_sub.cget("text")
    tapp.select_button("P1")
    assert tapp.turbo_mode.get() == "off"
    tapp.select_button("P2")
    assert tapp.turbo_mode.get() == "auto" and len(records(tapp)) == 1


def test_off_removes_it(tapp):
    turn(tapp, True)
    turn(tapp, False)
    assert records(tapp) == [] and tapp.turbo_mode.get() == "off" and "turbo" not in tapp.map_sub.cget("text")


def test_changing_the_function_rewrites_the_turbo(tapp, fake):
    turn(tapp, True)
    tapp.pick_function("X")
    pump(tapp, lambda: not tapp.busy and tapp._turbo_job is None)
    assert struct.unpack_from("<H", fake.macros[3, 0], 2)[0] == 0x10
    assert config.decode(tapp.base)["slots"][0]["mapping"]["P2"] == "X"


def test_a_function_that_cannot_repeat_turns_it_off(tapp):
    turn(tapp, True)
    tapp.pick_function("Home")
    pump(tapp, lambda: not tapp.busy and tapp._turbo_job is None)
    assert records(tapp) == [] and tapp.turbo_mode.get() == "off" and "Turbo" in tapp.status.cget("text")


@pytest.mark.parametrize("function", ["None", "LT", "Home"])
def test_needs_a_function_that_can_repeat(tapp, function):
    tapp.v["keys"]["P2"].set(function)
    turn(tapp, True)
    assert tapp.turbo_mode.get() == "off" and "Escolha" in tapp.status.cget("text") and records(tapp) == []


def test_refused_when_the_button_has_a_macro_or_all_are_in_use(tapp):
    rec = tapp.doc["slots"][0]["macros"]["records"]
    rec[0].update(max_steps=1, key_map=PL, name="Macro PL")
    turn(tapp, True)
    assert tapp.turbo_mode.get() == "off" and "já tem uma macro" in tapp.status.cget("text")
    for r in tapp.doc["slots"][0]["macros"]["records"]:        # gather() replaced the slot
        r.update(max_steps=1, key_map="0x00002000", name="Outra")
    turn(tapp, True)
    assert tapp.turbo_mode.get() == "off" and "quatro" in tapp.status.cget("text")


def test_empty_profile_puts_the_switch_back(tapp):
    tapp.select_slot(1)
    pump(tapp)
    tapp.v["keys"]["P2"].set("A")
    tapp.doc["slots"][1]["flag"] = "off"
    tapp.v["enabled"].set(False)
    turn(tapp, True)
    assert tapp.turbo_mode.get() == "off"


def settle(app):
    pump(app, lambda: not app.busy and app._turbo_job is None)


def test_a_busy_app_applies_the_switch_and_the_new_function_later(tapp, fake):
    tapp.busy = True
    tapp.turbo_mode.set("auto")
    tapp.turbo_mode.set("auto")                                    # flipped again while waiting: one retry
    tapp.after(30, lambda: setattr(tapp, "busy", False))
    settle(tapp)
    assert records(tapp)[0]["name"] == "Turbo PL"
    tapp.busy = True
    tapp.pick_function("X")
    tapp.after(30, lambda: setattr(tapp, "busy", False))
    settle(tapp)
    assert struct.unpack_from("<H", fake.macros[3, 0], 2)[0] == 0x10


def test_a_waiting_switch_is_dropped_when_another_button_is_chosen(tapp):
    tapp.busy = True
    tapp.turbo_mode.set("auto")
    tapp.select_button("P1")
    tapp.busy = False
    settle(tapp)
    assert records(tapp) == [] and tapp.turbo_mode.get() == "off"


def test_failed_write_puts_the_switch_back(tapp, monkeypatch, dlg):
    from ultimate2 import device
    monkeypatch.setattr(device.Device, "read_macro", lambda *a: b"")
    turn(tapp, True)
    assert dlg.errors and tapp.turbo_mode.get() == "off"


def test_macro_tab_says_the_button_has_turbo(tapp):
    turn(tapp, True)
    tapp.macro_clear()
    tapp.macro_button.set("PL")
    tapp.show("buttons")
    tapp.buttons_tab.set("macro")
    pump(tapp)
    assert "Turbo" in tapp.macro_note.cget("text")
    tapp.macro_button.set("L4")
    pump(tapp)


def test_function_change_that_cannot_be_written_says_why(tapp):
    turn(tapp, True)
    tapp.readonly = True
    try:
        tapp.set_status("somente leitura")
        tapp.pick_function("X")
        settle(tapp)
    finally:
        tapp.readonly = False
    assert "Somente leitura" in tapp.status.cget("text")


def test_switching_off_without_a_turbo_writes_nothing(tapp, fake):
    fake.log.clear()
    turn(tapp, False)
    assert not fake.log


def positions(app):
    return {w.text: w for w in walk(app.turbo_row) if isinstance(w, widgets.Pill)}


def test_three_positions_with_single_unavailable(tapp, fake):
    chips = positions(tapp)
    assert list(chips) == ["Desligado", "Turbo Single", "Turbo Auto"]
    assert [c.enabled for c in chips.values()] == [True, False, True]
    assert chips["Desligado"].fill == theme.ACCENT
    fake.log.clear()
    click(tapp, chips["Turbo Single"])
    pump(tapp)
    assert tapp.turbo_mode.get() == "off" and not fake.log
    click(tapp, chips["Turbo Auto"])
    pump(tapp, lambda: not tapp.busy and tapp._turbo_job is None)
    assert records(tapp)[0]["name"] == "Turbo PL" and chips["Turbo Auto"].fill == theme.ACCENT
    fake.log.clear()
    click(tapp, chips["Turbo Auto"])                             # already there: nothing is written again
    pump(tapp)
    assert not fake.log
    click(tapp, chips["Desligado"])
    pump(tapp, lambda: not tapp.busy and tapp._turbo_job is None)
    assert records(tapp) == []
