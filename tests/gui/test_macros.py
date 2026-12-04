"""The Macros page: building steps, saving to the (fake) controller, reading back and removing."""
import struct

import pytest

from ultimate2 import config, macro, models
from ultimate2.gui import catalog, widgets

from .conftest import cfg_with, click, pump, walk


def chip(app, holder, text):
    return next(w for w in walk(holder) if isinstance(w, widgets.Pill) and w.text == text)


def press(app, text):
    click(app, chip(app, app.macro_frame, text))


def open_tab(app):
    app.show("buttons")
    app.buttons_tab.set("macro")


@pytest.fixture
def mapp(mk):
    """App on the Macro tab of the Buttons page with profile 1 enabled."""
    a = mk(cfg_with(0, mode=3))
    a.macro_keys.clear()                                          # the App is shared between tests
    a.macro_clear()
    a.macro_ms.set(100)
    a.macro_ms_text.set("100")
    a.macro_button.set("L4")
    a.paint_keys()
    open_tab(a)
    pump(a)
    return a


def add(app, keys, ms):
    for k in keys:
        click(app, chip(app, app.macro_key_box, k))
    app.macro_ms.set(ms)
    press(app, "Adicionar passo" if keys else "Adicionar pausa")


def listed(app):
    """The steps as the page lists them."""
    return [row[0].cget("text") for row in app.macro_rows]


def record(app, i=0):
    return config.decode(app.base)["slots"][0]["macros"]["records"][i]


def test_macros_are_a_tab_of_the_buttons_page(mk):
    a = mk(cfg_with(0, mode=3))
    assert "macros" not in a.pages and "macros" not in [k for _t, k in catalog.SECTIONS]
    a.show("buttons")
    a.buttons_tab.set("map")
    tabs = {w.text: w for w in walk(a.tab_bar) if isinstance(w, widgets.Pill)}
    assert list(tabs) == ["Mapeamento de Botões", "Macro"]
    assert a.map_frame.winfo_manager() == "pack" and a.macro_frame.winfo_manager() == ""
    click(a, tabs["Macro"])
    assert a.macro_frame.winfo_manager() == "pack" and a.map_frame.winfo_manager() == "" and a.macros_visible()
    click(a, tabs["Mapeamento de Botões"])
    assert a.map_frame.winfo_manager() == "pack" and not a.macros_visible()


def test_models_without_macros_have_only_the_mapping(mk):
    a = mk(cfg_with(0, mode=3))
    a.show("buttons")
    a.buttons_tab.set("macro")
    pump(a)
    try:
        a.set_model(models.ULTIMATE_BT)
        assert a.tab_bar.winfo_manager() == "" and a.buttons_tab.get() == "map"
        assert a.map_frame.winfo_manager() == "pack"
    finally:
        a.set_model(models.ULTIMATE2)
    assert a.tab_bar.winfo_manager() == "pack"


def test_steps_are_listed_and_edited(mapp):
    add(mapp, ["A", "B"], 100)
    add(mapp, [], 250)
    assert mapp.macro_steps == [(100, 0x3000), (250, 0)]
    assert not mapp.macro_keys                                    # selection is cleared after each step
    assert listed(mapp) == ["1. A + B — 100 ms", "2. pausa — 250 ms"]
    press(mapp, "Apagar último")
    assert mapp.macro_steps == [(100, 0x3000)]
    press(mapp, "Limpar")
    press(mapp, "Apagar último")
    assert mapp.macro_steps == [] and listed(mapp) == [] and "Nenhum passo" in mapp.macro_empty.cget("text")


def test_key_chip_toggles_and_a_step_needs_a_key(mapp):
    click(mapp, chip(mapp, mapp.macro_key_box, "X"))
    click(mapp, chip(mapp, mapp.macro_key_box, "X"))
    press(mapp, "Adicionar passo")
    assert mapp.macro_steps == [] and "Escolha" in mapp.status.cget("text")


def test_steps_are_limited(mapp):
    mapp.macro_steps = [(10, 0)] * macro.MAX_STEPS
    press(mapp, "Adicionar pausa")
    assert len(mapp.macro_steps) == macro.MAX_STEPS and "200" in mapp.status.cget("text")


def test_save_writes_steps_and_header_then_reads_them_back(mapp, fake, dlg):
    chip_pr = chip(mapp, mapp.macro_frame, "PR")
    click(mapp, chip_pr)
    pump(mapp)
    add(mapp, ["A"], 300)
    add(mapp, ["B"], 300)
    press(mapp, "Salvar macro no controle")
    pump(mapp)
    assert bytes(fake.macros[3, 0][:32]) == macro.encode_steps([(300, 0x2000), (300, 0x1000)])
    assert record(mapp)["key_map"] == "0x02000000" and record(mapp)["max_steps"] == 2
    assert "✓" in mapp.status.cget("text") and not dlg.errors
    mapp.macro_steps = []
    click(mapp, chip(mapp, mapp.macro_frame, "L4"))            # no macro there
    pump(mapp)
    assert mapp.macro_steps == []
    click(mapp, chip_pr)
    pump(mapp)
    assert mapp.macro_steps == [(300, 0x2000), (300, 0x1000)]


def test_remove_only_when_there_is_a_macro(mapp):
    press(mapp, "Remover macro")
    assert "não há macro" in mapp.status.cget("text").lower()
    add(mapp, ["A"], 50)
    press(mapp, "Salvar macro no controle")
    pump(mapp)
    press(mapp, "Remover macro")
    pump(mapp)
    assert record(mapp)["max_steps"] == 0 and mapp.macro_steps == []


def test_save_needs_steps_and_a_custom_profile(mapp):
    press(mapp, "Salvar macro no controle")
    assert "pelo menos um passo" in mapp.status.cget("text")
    mapp.select_slot(1)
    pump(mapp)
    add(mapp, ["A"], 50)
    press(mapp, "Salvar macro no controle")
    assert "perfil" in mapp.status.cget("text")


def test_pending_changes_are_saved_together(mapp, fake):
    mapp.v["keys"]["A"].set("B")
    add(mapp, ["X"], 50)
    press(mapp, "Salvar macro no controle")
    pump(mapp)
    s = config.decode(bytes(fake.cfg))["slots"][0]
    assert s["mapping"]["A"] == "B" and s["macros"]["total_cnt"] == 1 and mapp._save_job is None


def test_warns_when_the_button_also_has_a_function(mapp):
    assert not mapp.macro_note.cget("text")
    mapp.v["keys"]["P3"].set("A")
    mapp.refresh_macro()
    pump(mapp)
    assert "também" in mapp.macro_note.cget("text")


def test_macro_with_things_this_page_cannot_edit(mapp, fake):
    add(mapp, ["A"], 50)
    press(mapp, "Salvar macro no controle")
    pump(mapp)
    struct.pack_into("<H", fake.macros[3, 0], 4, 0x00FF)           # a trigger value
    mapp.refresh_macro()
    pump(mapp)
    assert mapp.macro_steps == [] and "não consegue editar" in mapp.macro_note.cget("text")


def test_busy_app_does_nothing_and_refresh_waits(mapp):
    add(mapp, ["A"], 50)
    mapp.busy = True
    press(mapp, "Salvar macro no controle")
    press(mapp, "Remover macro")
    mapp.refresh_macro()
    assert "Aguarde" in mapp.status.cget("text")
    mapp.busy = False
    pump(mapp, lambda: mapp._macro_job is None and not mapp.busy)


def test_nothing_happens_without_a_controller(mapp):
    mapp.doc = None
    mapp.refresh_macro()
    press(mapp, "Salvar macro no controle")
    press(mapp, "Remover macro")
    assert not mapp.busy


def test_failed_write_keeps_the_old_header(mapp, monkeypatch, dlg):
    from ultimate2 import device
    monkeypatch.setattr(device.Device, "read_macro", lambda *a: b"")
    before = mapp.base
    add(mapp, ["A"], 50)
    press(mapp, "Salvar macro no controle")
    pump(mapp)
    assert mapp.base == before and dlg.errors


def pill(app, text):
    return next(w for w in walk(app.macro_pager) if isinstance(w, widgets.Pill) and w.text == text)


def test_long_lists_are_paged_and_start_at_the_newest(mapp):
    assert mapp.macro_pager.winfo_manager() == ""
    mapp.macro_steps = [(10 + i, 0) for i in range(20)]
    mapp.show_steps(19)
    assert len(mapp.macro_rows) == 8 and listed(mapp)[-1].startswith("20.") and mapp.macro_pager.winfo_manager() == "pack"
    click(mapp, pill(mapp, "▲ anteriores"))
    assert listed(mapp)[0].startswith("5.")
    click(mapp, pill(mapp, "▲ anteriores"))
    click(mapp, pill(mapp, "▲ anteriores"))
    assert listed(mapp)[0].startswith("1.")
    click(mapp, pill(mapp, "▼ próximos"))
    assert listed(mapp)[0].startswith("9.")


def test_all_four_macros_in_use(mapp):
    for b in ("PR", "PL", "L4", "R4"):
        mapp.doc["slots"][0]["macros"]["records"][["PR", "PL", "L4", "R4"].index(b)] = dict(
            mapp.doc["slots"][0]["macros"]["records"][0], max_steps=1, key_map="0x00002000")
    add(mapp, ["A"], 50)
    press(mapp, "Salvar macro no controle")
    assert "quatro macros" in mapp.status.cget("text") and not mapp.busy


def test_header_that_does_not_stick_is_reported(mapp, fake, dlg):
    fake.corrupt_commit = False
    add(mapp, ["A"], 50)
    press(mapp, "Salvar macro no controle")
    pump(mapp)
    from ultimate2 import config as c
    original = c.same
    c.same = lambda *a, **k: False
    try:
        press(mapp, "Remover macro")                              # header only: no step area to write
        pump(mapp)
    finally:
        c.same = original
    assert dlg.errors and record(mapp)["max_steps"] == 1


def test_new_steps_with_the_same_header_only_write_the_area(mapp, fake):
    add(mapp, ["A"], 50)
    press(mapp, "Salvar macro no controle")
    pump(mapp)
    mapp.macro_clear()
    add(mapp, ["B"], 50)
    fake.log.clear()
    press(mapp, "Salvar macro no controle")
    pump(mapp)
    assert bytes(fake.macros[3, 0][:4]) == struct.pack("<2H", 50, 0x1000)
    assert 1 not in [c for c, *_ in fake.log]                      # no write to the config record


def test_unsaved_steps_survive_changing_button_and_reloading(mapp):
    add(mapp, ["A"], 50)
    click(mapp, chip(mapp, mapp.macro_frame, "PR"))
    pump(mapp)
    mapp.read_device()
    pump(mapp)
    assert mapp.macro_steps == [(50, 0x2000)] and "não salvos" in mapp.macro_note.cget("text")
    press(mapp, "Limpar")
    mapp.refresh_macro()
    assert mapp.macro_steps == [] and not mapp.macro_note.cget("text")


def three(app):
    add(app, ["A"], 10)
    add(app, ["B"], 20)
    add(app, ["X"], 30)


def test_steps_move_up_and_down_without_deleting(mapp):
    three(mapp)
    click(mapp, mapp.macro_rows[2][1])                          # third step up
    assert mapp.macro_steps == [(10, 0x2000), (30, 0x10), (20, 0x1000)] and mapp.macro_dirty
    click(mapp, mapp.macro_rows[0][2])                          # first step down
    assert [ms for ms, _k in mapp.macro_steps] == [30, 10, 20]
    assert listed(mapp)[0] == "1. X — 30 ms"
    assert not mapp.macro_rows[0][1].enabled and not mapp.macro_rows[2][2].enabled
    click(mapp, mapp.macro_rows[0][1])                          # already first
    click(mapp, mapp.macro_rows[2][2])                          # already last
    assert [ms for ms, _k in mapp.macro_steps] == [30, 10, 20]
    click(mapp, mapp.macro_rows[1][3])                          # remove one in the middle
    assert [ms for ms, _k in mapp.macro_steps] == [30, 20] and mapp.macro_dirty


def test_moving_across_a_page_keeps_the_step_in_view(mapp):
    mapp.macro_steps = [(10 + i, 0) for i in range(10)]
    mapp.show_steps(0)
    click(mapp, mapp.macro_rows[7][2])                          # 8th goes to the 9th place
    assert "9. pausa — 17 ms" in listed(mapp)


def test_moved_steps_are_saved_in_the_new_order(mapp, fake):
    three(mapp)
    click(mapp, mapp.macro_rows[2][1])
    press(mapp, "Salvar macro no controle")
    pump(mapp)
    assert bytes(fake.macros[3, 0][:32]) == macro.encode_steps([(10, 0x2000), (30, 0x10), (20, 0x1000)])


def test_duration_can_be_typed(mapp):
    mapp.macro_ms_text.set("5000")                               # past the end of the slider
    assert mapp.macro_ms.get() == 5000
    press(mapp, "Adicionar pausa")
    assert mapp.macro_steps == [(5000, 0)]
    mapp.macro_ms.set(120)                                       # moving the slider updates the field
    assert mapp.macro_ms_text.get() == "120"
    mapp.macro_ms_text.set("7")
    press(mapp, "Adicionar pausa")
    assert mapp.macro_steps[-1] == (7, 0)


@pytest.mark.parametrize("typed", ["", "abc", "0", "65536", "-5", "1.5"])
def test_a_bad_typed_duration_adds_nothing(mapp, typed):
    mapp.macro_ms_text.set(typed)
    press(mapp, "Adicionar pausa")
    assert mapp.macro_steps == [] and "65535" in mapp.status.cget("text")
