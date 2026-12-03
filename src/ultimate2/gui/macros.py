"""Mixin: the Macros page. Unlike the other pages nothing here is saved on its own: a macro is written (steps first,
then the header) only by its save and remove buttons."""
import copy
import tkinter as tk

from .. import config, macro
from . import theme
from .i18n import _
from .theme import ACCENT, BG, FG, MUTED, TILE, TILE_HI, WARN

BITS = {n: macro.STEP_KEYS[n.lower()] for n in config.COMBO_KEYS if n.lower() in macro.STEP_KEYS}


class Macros:
    def _p_macros(self, p):
        s = self.s
        self.macro_button = tk.StringVar(value="L4")
        self.macro_ms = tk.IntVar(value=100)
        self.macro_keys = set()          # buttons of the step being built
        self.macro_steps = []            # [(ms, key bits)] shown on the page
        self._macro_job = None
        self.macro_dirty = False         # steps typed here and not saved yet: never replaced by a read
        cols = self.row(p)
        left = tk.Frame(cols, bg=BG)
        left.pack(side="left", fill="both", expand=True)
        c = self.card(left, _("Botão que inicia a macro"))
        self.chips(c, self.macro_button, [(b, b) for b in macro.TRIGGERS], 4)
        self.macro_note = tk.Label(c, bg=TILE, fg=WARN, font=theme.font(9), justify="left", wraplength=int(480 * s))
        self.macro_note.pack(anchor="w")
        c = self.card(left, _("Novo passo"))
        self.macro_key_box = tk.Frame(c, bg=TILE)
        self.macro_key_box.pack(fill="x")
        self.macro_key_chips = {}
        for i, name in enumerate(BITS):
            chip = self.button(self.macro_key_box, name, lambda n=name: self.macro_toggle(n))
            chip.grid(row=i // 7, column=i % 7, sticky="ew", padx=int(2 * s), pady=int(2 * s))
            self.macro_key_chips[name] = chip
        for col in range(7):
            self.macro_key_box.columnconfigure(col, weight=1)
        self.slider(c, _("Duração"), self.macro_ms, 20, 2000, lambda v: f"{v} ms")
        r = tk.Frame(c, bg=TILE)
        r.pack(fill="x")
        self.button(r, _("Adicionar passo"), lambda: self.macro_add(False)).pack(side="left", padx=(0, int(8 * s)))
        self.button(r, _("Adicionar pausa"), lambda: self.macro_add(True)).pack(side="left")
        c = self.card(cols, _("Passos"), side="left")
        self.macro_list = tk.Label(c, bg=TILE, fg=FG, font=theme.font(10), justify="left", anchor="nw")
        self.macro_list.pack(fill="both", expand=True, anchor="w")
        for text, cmd in ((_("Apagar último"), self.macro_pop), (_("Limpar"), self.macro_clear),
                          (_("Salvar macro no controle"), self.macro_save), (_("Remover macro"), self.macro_remove)):
            self.button(c, text, cmd).pack(anchor="w", pady=int(3 * s))
        self.macro_button.trace_add("write", lambda *_a: self.refresh_macro())
        self.show_steps()

    # ------------------------------------------------------------ editing
    def macro_toggle(self, name):
        self.macro_keys ^= {name}
        self.paint_keys()

    def paint_keys(self):
        for name, chip in self.macro_key_chips.items():
            on = name in self.macro_keys
            chip.set(fill=ACCENT if on else TILE_HI, fg=BG if on else FG)

    def macro_add(self, pause):
        if not pause and not self.macro_keys:
            self.set_status(_("Escolha pelo menos um botão para o passo."), True)
            return
        if len(self.macro_steps) >= macro.MAX_STEPS:
            self.set_status(_("A macro já tem o máximo de {} passos.").format(macro.MAX_STEPS), True)
            return
        bits = 0 if pause else sum(BITS[n] for n in self.macro_keys)
        self.macro_steps.append((self.macro_ms.get(), bits))
        self.macro_dirty = True
        if not pause:
            self.macro_keys = set()
            self.paint_keys()
        self.show_steps()

    def macro_pop(self):
        del self.macro_steps[-1:]
        self.macro_dirty = bool(self.macro_steps)
        self.show_steps()

    def macro_clear(self):
        self.macro_steps, self.macro_dirty = [], False
        self.show_steps()

    def show_steps(self):
        lines = [f"{i}. {' + '.join(n for n, b in BITS.items() if bits & b) or _('pausa')} — {ms} ms"
                 for i, (ms, bits) in enumerate(self.macro_steps, 1)]
        if len(lines) > 12:                       # the newest are the ones being edited
            lines = ["…"] + lines[-12:]
        self.macro_list.configure(text="\n".join(lines) or _("Nenhum passo ainda."),
                                  fg=FG if lines else MUTED)

    # ------------------------------------------------------------ the controller
    def _record(self):
        """``(index, record)`` of the chosen button's macro in the shown profile, or ``(None, None)``."""
        s = self.doc["slots"][self.slot]
        code = macro.CODES[macro.TRIGGERS[self.macro_button.get()]]
        if s["flag"] == "enabled" and s["macros"]["flag"] == "enabled":
            for i, r in enumerate(s["macros"]["records"]):
                if r["max_steps"] and r["key_map"] == f"0x{code:08x}":
                    return i, r
        return None, None

    def refresh_macro(self):
        """Show the macro the chosen button has on the controller (read in the background)."""
        if self._macro_job:
            self.after_cancel(self._macro_job)
            self._macro_job = None
        if self.doc is None or not self.model.macros or self.preview_only:
            return
        if self.busy:
            self._macro_job = self.after(100, self.refresh_macro)
            return
        function = self.v["keys"][macro.TRIGGERS[self.macro_button.get()]].get()
        note = "" if function in ("", "None") else _(
            "Este botão também tem a função {}. Para rodar só a macro, deixe-o como None na página Botões.").format(function)
        if self.macro_dirty:
            unsaved = _("Há passos não salvos na lista. Use Limpar e escolha o botão para ver a macro gravada.")
            self.macro_note.configure(text="\n".join(x for x in (note, unsaved) if x))
            return
        self.macro_note.configure(text=note)
        self.macro_clear()
        index, record = self._record()
        if index is None:
            return
        mode, slot, count = self.doc["gamepad_mode"], self.slot, min(record["max_steps"], macro.MAX_STEPS)

        def done(data):
            steps = macro.decode_steps(data, count)
            if steps is None:
                self.macro_note.configure(text=_("Esta macro usa gatilhos ou analógicos, que esta página não consegue "
                                                 "editar. Salvar aqui a substitui."))
            else:
                self.macro_steps = steps
                self.show_steps()
            self.set_status("")
        self.run(_("Lendo a macro…"), lambda dev: dev.read_macro(mode, slot, index, 10 * count), done)

    def _can_write(self):
        if self.doc is None or self.preview_only or self.readonly:
            return False
        if self.busy:
            self.set_status(_("Aguarde o controle terminar e tente de novo."), True)
            return False
        if self._save_job:                        # pending edits go in the same save
            self.after_cancel(self._save_job)
            self._save_job = None
        self.gather()
        if self.doc["slots"][self.slot]["flag"] != "enabled":
            self.set_status(_("Este perfil está vazio: crie-o na página Perfil antes."), True)
            return False
        return True

    def macro_save(self):
        if not self._can_write():
            return
        if not self.macro_steps:
            self.set_status(_("Adicione pelo menos um passo."), True)
            return
        doc, steps = copy.deepcopy(self.doc), list(self.macro_steps)
        if self._record()[0] is None and doc["slots"][self.slot]["macros"]["flag"] == "enabled" \
                and all(r["max_steps"] for r in doc["slots"][self.slot]["macros"]["records"]):
            self.set_status(_("As quatro macros deste perfil estão em uso."), True)
            return
        index = macro.set_macro(doc, self.slot, self.macro_button.get(), len(steps))
        self._write(doc, (index, macro.encode_steps(steps)), _("✓ Macro salva no controle."))

    def macro_remove(self):
        if not self._can_write():
            return
        if self._record()[0] is None:
            self.set_status(_("Não há macro neste botão."), True)
            return
        doc = copy.deepcopy(self.doc)
        macro.remove_macro(doc, self.slot, self.macro_button.get())
        self._write(doc, None, _("✓ Macro removida."))

    def _write(self, doc, area, message):
        """``area``: ``(index, step bytes)`` to write before the header, or ``None``."""
        layout = self.model.layout or None
        new = config.encode(copy.deepcopy(doc), self.base, layout)[0]
        span = config.changed_span(self.base, new)
        mode, slot = doc["gamepad_mode"], self.slot

        def job(dev):
            failed = _("verificação falhou: o controle não guardou o que foi enviado")
            if area:                              # steps first: a failure leaves the header as it was
                index, data = area
                dev.write_macro(mode, slot, index, data)
                if dev.read_macro(mode, slot, index, len(data)) != data:
                    raise IOError(failed)
            if span:
                dev.write_config(new, *span)
                if not config.same(new, dev.read_config(), layout, span):
                    raise IOError(failed)

        def done(_r):
            self.doc, self.base = doc, new
            self.macro_dirty = False
            if area is None:
                self.macro_clear()
            self.set_status(message)
        self.run(_("Salvando no controle…"), job, done)
