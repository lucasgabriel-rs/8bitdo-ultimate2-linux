"""The Macros page: building steps, saving to the (fake) controller, reading back and removing."""
import struct

import pytest

from ultimate2 import config, macro, models
from ultimate2.gui import catalog, widgets

from .conftest import cfg_with, click, pump, walk


def chip(app, holder, text):
    return next(w for w in walk(holder) if isinstance(w, widgets.Pill) and w.text == text)


def press(app, text):
    click(app, chip(app, app.pages["macros"], text))


@pytest.fixture
def mapp(mk):
    """App on the Macros page with profile 1 enabled."""
    a = mk(cfg_with(0, mode=3))
    a.macro_keys.clear()                                          # the App is shared between tests
    a.macro_clear()
    a.macro_button.set("L4")
    a.paint_keys()
    a.show("macros")
    pump(a)
    return a


def add(app, keys, ms):
    for k in keys:
        click(app, chip(app, app.macro_key_box, k))
    app.macro_ms.set(ms)
    press(app, "Adicionar passo" if keys else "Adicionar pausa")


def record(app, i=0):
    return config.decode(app.base)["slots"][0]["macros"]["records"][i]


def test_only_models_with_macros_have_the_page():
    assert "macros" in [k for _t, k in catalog.sections(models.ULTIMATE2)]
    assert "macros" not in [k for _t, k in catalog.sections(models.ULTIMATE_BT)]


def test_steps_are_listed_and_edited(mapp):
    add(mapp, ["A", "B"], 100)
    add(mapp, [], 250)
    assert mapp.macro_steps == [(100, 0x3000), (250, 0)]
    assert not mapp.macro_keys                                    # selection is cleared after each step
    text = mapp.macro_list.cget("text")
    assert "1. A + B — 100 ms" in text and "2. pausa — 250 ms" in text
    press(mapp, "Apagar último")
    assert mapp.macro_steps == [(100, 0x3000)]
    press(mapp, "Limpar")
    press(mapp, "Apagar último")
    assert mapp.macro_steps == [] and "Nenhum passo" in mapp.macro_list.cget("text")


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
    chip_pr = chip(mapp, mapp.pages["macros"], "PR")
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
    click(mapp, chip(mapp, mapp.pages["macros"], "L4"))            # no macro there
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


def test_long_lists_show_the_newest_steps(mapp):
    mapp.macro_steps = [(10, 0)] * 15
    mapp.show_steps()
    lines = mapp.macro_list.cget("text").splitlines()
    assert lines[0] == "…" and len(lines) == 13 and lines[-1].startswith("15.")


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
    click(mapp, chip(mapp, mapp.pages["macros"], "PR"))
    pump(mapp)
    mapp.read_device()
    pump(mapp)
    assert mapp.macro_steps == [(50, 0x2000)] and "não salvos" in mapp.macro_note.cget("text")
    press(mapp, "Limpar")
    mapp.refresh_macro()
    assert mapp.macro_steps == [] and not mapp.macro_note.cget("text")
