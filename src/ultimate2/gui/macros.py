"""Mixin: the Macro tab of the Buttons page, and the Turbo switch. Unlike the other pages nothing here is saved on its own: a macro is written (steps first,
then the header) only by its save and remove buttons."""
import copy
import tkinter as tk

from .. import config, macro
from . import theme
from .i18n import _
from .theme import ACCENT, BG, FG, MUTED, TILE, TILE_HI, WARN
from .widgets import Pill, field

BITS = {n: macro.STEP_KEYS[n.lower()] for n in config.COMBO_KEYS if n.lower() in macro.STEP_KEYS}

PAGE = 8                 # steps listed at a time


def _valid_ms(text):
    """``text`` as a step duration, or ``None``."""
    return int(text) if text.isdigit() and 0 < int(text) <= 0xFFFF else None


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
        r.pack(fill="x", pady=(0, int(8 * s)))
        tk.Label(r, text=_("Ou digite o tempo (ms)"), bg=TILE, fg=MUTED, font=theme.font(9)).pack(side="left",
                                                                                          padx=(0, int(8 * s)))
        self.macro_ms_text = tk.StringVar(value=str(self.macro_ms.get()))
        field(r, self.macro_ms_text, 6, theme.font(10), s).master.pack(side="left")
        self.macro_ms_text.trace_add("write", lambda *_a: self.typed_ms())
        self.macro_ms.trace_add("write", lambda *_a: self.slid_ms())
        r = tk.Frame(c, bg=TILE)
        r.pack(fill="x")
        self.button(r, _("Adicionar passo"), lambda: self.macro_add(False)).pack(side="left", padx=(0, int(8 * s)))
        self.button(r, _("Adicionar pausa"), lambda: self.macro_add(True)).pack(side="left")
        c = self.card(cols, _("Passos"), side="left")
        self.macro_list = tk.Frame(c, bg=TILE)
        self.macro_list.pack(fill="x")
        self.macro_empty = tk.Label(c, text=_("Nenhum passo ainda."), bg=TILE, fg=MUTED, font=theme.font(10))
        self.macro_rows, self.macro_top = [], 0      # shown rows: (label, up, down, remove); first step shown
        self.macro_pager = tk.Frame(c, bg=TILE)
        for text, move in ((_("▲ anteriores"), -PAGE), (_("▼ próximos"), PAGE)):
            self.button(self.macro_pager, text, lambda m=move: self.show_steps(top=self.macro_top + m)).pack(
                side="left", padx=(0, int(8 * s)))
        self.macro_buttons = tk.Frame(c, bg=TILE)
        self.macro_buttons.pack(anchor="w", pady=(int(8 * s), 0))
        for text, cmd in ((_("Apagar último"), self.macro_pop), (_("Limpar"), self.macro_clear),
                          (_("Salvar macro no controle"), self.macro_save), (_("Remover macro"), self.macro_remove)):
            self.button(self.macro_buttons, text, cmd).pack(anchor="w", pady=int(3 * s))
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

    def typed_ms(self):
        """The typed duration moves the slider as soon as it is a valid one."""
        ms = _valid_ms(self.macro_ms_text.get())
        if ms and ms != self.macro_ms.get():
            self.macro_ms.set(ms)

    def slid_ms(self):
        if _valid_ms(self.macro_ms_text.get()) != self.macro_ms.get():
            self.macro_ms_text.set(str(self.macro_ms.get()))

    def macro_add(self, pause):
        if not pause and not self.macro_keys:
            self.set_status(_("Escolha pelo menos um botão para o passo."), True)
            return
        if len(self.macro_steps) >= macro.MAX_STEPS:
            self.set_status(_("A macro já tem o máximo de {} passos.").format(macro.MAX_STEPS), True)
            return
        ms = _valid_ms(self.macro_ms_text.get())
        if not ms:
            self.set_status(_("Digite um tempo de 1 a 65535 ms."), True)
            return
        bits = 0 if pause else sum(BITS[n] for n in self.macro_keys)
        self.macro_steps.append((ms, bits))
        self.macro_dirty = True
        if not pause:
            self.macro_keys = set()
            self.paint_keys()
        self.show_steps(len(self.macro_steps) - 1)

    def macro_pop(self):
        self.remove_step(len(self.macro_steps) - 1)

    def remove_step(self, i):
        if 0 <= i < len(self.macro_steps):
            del self.macro_steps[i]
        self.macro_dirty = bool(self.macro_steps)
        self.show_steps(i - 1)

    def move_step(self, i, to):
        """Swap step ``i`` with its neighbour at ``to`` (-1 up, +1 down)."""
        j = i + to
        steps = self.macro_steps
        steps[i], steps[j] = steps[j], steps[i]
        self.macro_dirty = True
        self.show_steps(j)

    def macro_clear(self):
        self.macro_steps, self.macro_dirty = [], False
        self.show_steps()

    def show_steps(self, see=None, top=None):
        """List a page of steps with their move and remove buttons; ``see``: a step that must be on it."""
        total = len(self.macro_steps)
        top = self.macro_top if top is None else top
        if see is not None and not top <= see < top + PAGE:
            top = see if see < top else see - PAGE + 1
        self.macro_top = top = max(0, min(top, total - PAGE))
        for w in self.macro_list.winfo_children():
            w.destroy()
        self.macro_rows = []
        s = self.s
        for i in range(top, min(top + PAGE, total)):
            ms, bits = self.macro_steps[i]
            keys = " + ".join(n for n, b in BITS.items() if bits & b) or _("pausa")
            row = tk.Frame(self.macro_list, bg=TILE)
            row.pack(fill="x", pady=int(1 * s))
            label = tk.Label(row, text=f"{i + 1}. {keys} — {ms} ms", bg=TILE, fg=FG, font=theme.font(10), anchor="w")
            label.pack(side="left")
            buttons = [Pill(row, text, s, cmd=cmd, font=theme.font(9), radius=8, padx=8, pady=3) for text, cmd in
                       (("↑", lambda i=i: self.move_step(i, -1)), ("↓", lambda i=i: self.move_step(i, 1)),
                        ("✕", lambda i=i: self.remove_step(i)))]
            for b in reversed(buttons):
                b.pack(side="right", padx=int(2 * s))
            buttons[0].set_enabled(i > 0)
            buttons[1].set_enabled(i < total - 1)
            self.macro_rows.append((label, *buttons))
        if total:
            self.macro_empty.pack_forget()
        else:
            self.macro_empty.pack(anchor="w", before=self.macro_buttons)
        if total > PAGE:
            self.macro_pager.pack(anchor="w", pady=(int(6 * s), 0), before=self.macro_buttons)
        else:
            self.macro_pager.pack_forget()

    # ------------------------------------------------------------ the controller
    def _record(self, button=None):
        """``(index, record)`` of the macro of ``button`` (default: the Macros page's choice) in the shown profile,
        or ``(None, None)``."""
        s = self.doc["slots"][self.slot]
        code = macro.CODES[macro.TRIGGERS[button or self.macro_button.get()]]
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
            "Este botão também tem a função {}. Para rodar só a macro, deixe-o como None na aba Mapeamento de Botões.").format(function)
        if self.macro_dirty:
            unsaved = _("Há passos não salvos na lista. Use Limpar e escolha o botão para ver a macro gravada.")
            self.macro_note.configure(text="\n".join(x for x in (note, unsaved) if x))
            return
        self.macro_note.configure(text=note)
        self.macro_clear()
        index, record = self._record()
        if index is None:
            return
        if macro.is_turbo(record):
            self.macro_note.configure(text=_("Este botão está com Turbo (aba Mapeamento de Botões). Salvar aqui o substitui."))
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

    # ------------------------------------------------------------ turbo (the Buttons page switch)
    def turbo_record(self, button=None):
        """``(printed name, record)`` of the turbo on ``button`` (default: the selected one), or ``(None, None)``."""
        name = next((n for n, b in macro.TRIGGERS.items() if b == (button or self.sel_btn)), None)
        if name is None or self.doc is None or not self.model.macros:
            return None, None
        record = self._record(name)[1]
        return (name, record) if macro.is_turbo(record) else (None, None)

    def sync_turbo(self):
        """Put the switch where the controller is."""
        self._turbo_syncing = True
        self.turbo_mode.set("off" if self.turbo_record()[0] is None else "auto")
        self._turbo_syncing = False

    def _settle_turbo(self):
        """After a write (or its failure) show what really got saved."""
        if self.busy:
            self._turbo_job = self.after(50, self._settle_turbo)
            return
        self._turbo_job = None
        self.sync_turbo()
        self.refresh_mapping()

    def _turbo_waits(self, action):
        """While the app talks to the controller (it polls often), try ``action`` again shortly, on the same button."""
        if not self.busy:
            return False
        button, slot = self.sel_btn, self.slot

        def again():
            self._turbo_job = None
            if (self.sel_btn, self.slot) == (button, slot):
                action()
        if self._turbo_job:
            self.after_cancel(self._turbo_job)
        self._turbo_job = self.after(100, again)
        return True

    def turbo_changed(self):
        """The user picked a position of the switch."""
        if self._turbo_syncing or self._turbo_waits(self.turbo_changed):
            return
        on = self.turbo_mode.get() == "auto"
        if on == (self.turbo_record()[0] is not None):          # already there
            return
        problem = self._set_turbo(on)
        if problem:
            self.set_status(problem, True)
        self._settle_turbo()

    def turbo_follow(self):
        """The function of a turbo button changed: repeat the new one, or drop the turbo if it cannot repeat."""
        if self.turbo_record()[0] is None or self._turbo_waits(self.turbo_follow):
            return
        keeps = macro.turbo_keys(self.v["keys"][self.sel_btn].get()) is not None
        problem = self._set_turbo(keeps)
        if problem:
            self.set_status(problem, True)
        elif not keeps:
            self.set_status(_("Turbo desligado: essa função não pode repetir."), True)
        self._settle_turbo()

    def _set_turbo(self, on):
        """Write or remove the turbo of the selected button; returns why not, or ``None`` once started."""
        button = next(n for n, b in macro.TRIGGERS.items() if b == self.sel_btn)
        keys = macro.turbo_keys(self.v["keys"][self.sel_btn].get())
        if on and keys is None:
            return _("Escolha antes uma função para repetir (A, B, X, Y, LB, RB, L3, R3, Select, Start ou as setas).")
        if not self._can_write():
            return self.status.cget("text") or None
        record = self._record(button)[1]
        doc = copy.deepcopy(self.doc)
        if not on:                                # only asked for when the button has a turbo
            macro.remove_macro(doc, self.slot, button)
            self._write(doc, None, _("✓ Turbo desligado."))
            return None
        if record and not macro.is_turbo(record):
            return _("Este botão já tem uma macro; remova-a na aba Macro antes.")
        section = doc["slots"][self.slot]["macros"]
        if not record and section["flag"] == "enabled" and all(r["max_steps"] for r in section["records"]):
            return _("As quatro macros deste perfil estão em uso.")
        index = macro.set_macro(doc, self.slot, button, 2, macro.FOREVER, name=f"Turbo {button}")
        self._write(doc, (index, macro.encode_steps(macro.turbo_steps(keys))), _("✓ Turbo ligado."))
        return None
