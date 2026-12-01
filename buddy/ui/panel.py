"""Painel com o foco, as tarefas, a música, o campo de comando e os ajustes."""

import tkinter as tk

from buddy.config import LIMITS, SPRITE_SIZES
from buddy.pomodoro import Phase, format_seconds
from buddy.ui import theme
from buddy.ui.music_view import MusicView
from buddy.ui.popup import Popup
from buddy.ui.tasks_view import TasksView

PLACEHOLDER = "comando ou pedido ao agente…"

SETTING_LABELS = {
    "focus_minutes": "Foco (min)",
    "break_minutes": "Pausa (min)",
    "cycles": "Ciclos (0 = sem fim)",
}


class Panel(Popup):
    def __init__(self, root, width, scale, settings, actions):
        """`actions(nome, **parâmetros)` executa uma ação do aplicativo."""
        super().__init__(root, width)
        self.settings = settings
        self.actions = actions
        self.scale = scale
        self.gap = round(6 * scale)
        self.padding = round(14 * scale)
        self._layout = None
        # Largura de quebra de linha, com folga para as bordas internas dos rótulos.
        self.wrap = width - 2 * self.padding - round(12 * scale)
        self._showing_settings = False
        self.page = "focus"
        self.agent_active = False
        self.unread = False  # resposta que chegou com o painel fechado

        self._build_header()
        self.main = tk.Frame(self.body, bg=theme.BACKGROUND)
        self.main.pack(fill="x", padx=self.padding, pady=(0, self.padding))
        self._build_main()
        self.show_page("focus")
        self.settings_frame = tk.Frame(self.body, bg=theme.BACKGROUND)
        self._build_settings()

        self.window.bind("<Escape>", lambda _event: self.actions("close_panel"))

    # Construção

    def _build_header(self):
        header = tk.Frame(self.body, bg=theme.BACKGROUND)
        header.pack(fill="x", padx=self.padding, pady=(self.gap, 0))
        self.title = theme.label(header, "Desktop Buddy", font=theme.FONT_BOLD, fg=theme.MUTED)
        self.title.pack(side="left")
        small = {"bg": theme.BACKGROUND, "highlightbackground": theme.BACKGROUND, "width": 3}
        theme.button(header, "✕", lambda: self.actions("close_panel"), **small).pack(side="right")
        small["width"] = 7
        self.settings_button = theme.button(header, "Ajustes", self.toggle_settings, **small)
        self.settings_button.pack(side="right")

    def _build_main(self):
        """Abas no topo; o campo de comando e o agente valem para as duas."""
        tabs = tk.Frame(self.main, bg=theme.BACKGROUND)
        tabs.pack(fill="x", pady=(0, self.gap))
        self.tabs = {}
        for column, (key, text) in enumerate((("focus", "Foco"), ("tasks", "Tarefas"), ("music", "Música"))):
            button = theme.button(tabs, text, lambda k=key: self._select_tab(k))
            button.grid(row=0, column=column, sticky="ew", padx=(0 if column == 0 else self.gap, 0))
            tabs.columnconfigure(column, weight=1, uniform="tabs")
            self.tabs[key] = button

        self.pages = tk.Frame(self.main, bg=theme.BACKGROUND)
        self.pages.pack(fill="x")
        self.focus_page = tk.Frame(self.pages, bg=theme.BACKGROUND)
        self.tasks = TasksView(
            self.pages, self.width - 2 * self.padding, self.scale, self.actions, self._resize
        )

        self.music = MusicView(
            self.pages, self.width - 2 * self.padding, self.scale, self.actions, self._resize
        )

        self.time = theme.label(self.focus_page, font=theme.FONT_TIMER)
        self.time.pack()
        self.detail = theme.label(self.focus_page, font=theme.FONT_SMALL, fg=theme.MUTED)
        self.detail.pack(pady=(0, self.gap))
        self.current = theme.label(
            self.focus_page, font=theme.FONT_SMALL, fg=theme.FOCUS, wraplength=self.wrap
        )

        self.controls = tk.Frame(self.focus_page, bg=theme.BACKGROUND)
        self.controls.pack(fill="x")

        self.entry_text = tk.StringVar()
        self.entry = tk.Entry(
            self.main,
            textvariable=self.entry_text,
            font=theme.FONT,
            bg=theme.SURFACE,
            fg=theme.TEXT,
            insertbackground=theme.TEXT,
            relief="flat",
            highlightthickness=1,
            highlightbackground=theme.BORDER,
            highlightcolor=theme.ACCENT,
        )
        self.entry.pack(fill="x", pady=(2 * self.gap, 0), ipady=self.gap)
        self.entry.bind("<Return>", self._submit)
        self.placeholder = theme.label(
            self.entry, PLACEHOLDER, bg=theme.SURFACE, fg=theme.MUTED, cursor="xterm", bd=0, padx=0, pady=0
        )
        self.placeholder.bind("<Button-1>", lambda _event: self.entry.focus_set())
        self.entry_text.trace_add("write", lambda *_args: self._update_placeholder())
        self._update_placeholder()

        self._build_agent_area()

        self.feedback = theme.label(
            self.main,
            font=theme.FONT_SMALL,
            fg=theme.MUTED,
            wraplength=self.wrap,
            justify="left",
            anchor="w",
        )

    def _build_agent_area(self):
        """Mostra o pedido, as funções executadas e o botão de cancelar."""
        self.agent_area = tk.Frame(self.main, bg=theme.BACKGROUND)
        style = {"font": theme.FONT_SMALL, "wraplength": self.wrap, "justify": "left", "anchor": "w"}
        self.agent_request = theme.label(self.agent_area, fg=theme.TEXT, **style)
        self.agent_request.pack(fill="x")
        self.agent_steps = theme.label(self.agent_area, fg=theme.MUTED, **style)
        self._steps = []
        self.confirmation = None
        self.agent_status = tk.Frame(self.agent_area, bg=theme.BACKGROUND)
        theme.label(self.agent_status, "Pensando…", font=theme.FONT_SMALL, fg=theme.ACCENT).pack(side="left")
        theme.button(
            self.agent_status, "Cancelar", lambda: self.actions("cancel_agent"), font=theme.FONT_SMALL
        ).pack(side="right", ipadx=6)

    def _build_settings(self):
        frame = self.settings_frame
        frame.columnconfigure(0, weight=1)
        self.fields = {}
        for row, (key, text) in enumerate(SETTING_LABELS.items()):
            theme.label(frame, text, anchor="w").grid(row=row, column=0, sticky="w", pady=2)
            variable = tk.StringVar()
            minimum, maximum = LIMITS[key]
            self._spinbox(frame, variable, from_=minimum, to=maximum).grid(row=row, column=1, pady=2)
            self.fields[key] = variable

        row = len(SETTING_LABELS)
        theme.label(frame, "Tamanho do Buddy", anchor="w").grid(row=row, column=0, sticky="w", pady=2)
        self.size = tk.StringVar()
        self._spinbox(frame, self.size, values=SPRITE_SIZES, state="readonly").grid(row=row, column=1)

        self.sound = tk.BooleanVar()
        self._checkbox(frame, "Som ao trocar de fase", self.sound).grid(
            row=row + 1, column=0, columnspan=2, sticky="w", pady=2
        )

        self.music_sync = tk.BooleanVar()
        self._checkbox(frame, "Pausar a música no intervalo", self.music_sync).grid(
            row=row + 2, column=0, columnspan=2, sticky="w", pady=2
        )
        self.agent_enabled = tk.BooleanVar()
        self._checkbox(frame, "Usar o agente (Gemini)", self.agent_enabled).grid(
            row=row + 3, column=0, columnspan=2, sticky="w", pady=2
        )

        self.settings_error = theme.label(frame, font=theme.FONT_SMALL, fg=theme.ERROR)
        self.settings_error.grid(row=row + 4, column=0, columnspan=2, sticky="w")
        theme.button(frame, "Salvar", self._save_settings, primary=True).grid(
            row=row + 5, column=0, columnspan=2, sticky="ew", pady=(self.gap, 0), ipady=2
        )

    @staticmethod
    def _checkbox(parent, text, variable):
        return tk.Checkbutton(
            parent,
            text=text,
            variable=variable,
            font=theme.FONT,
            bg=theme.BACKGROUND,
            fg=theme.TEXT,
            activebackground=theme.BACKGROUND,
            activeforeground=theme.TEXT,
            selectcolor=theme.SURFACE,
        )

    def _spinbox(self, parent, variable, **options):
        state = options.pop("state", "normal")
        box = tk.Spinbox(
            parent,
            width=6,
            font=theme.FONT,
            justify="center",
            relief="flat",
            bg=theme.SURFACE,
            fg=theme.TEXT,
            readonlybackground=theme.SURFACE,
            buttonbackground=theme.SURFACE,
            insertbackground=theme.TEXT,
            **options,
        )
        # O Spinbox sobrescreve a variável ao nascer; ligá-la depois evita isso.
        box.config(textvariable=variable, state=state)
        box.bind("<Return>", lambda _event: self._save_settings())
        return box

    # Exibição

    def open(self):
        self._showing_settings = False
        self._show_page()
        if self.unread:
            self.unread = False
        elif not self.agent_active:
            self.set_feedback("")
            self.clear_agent_steps()
        self.window.deiconify()
        self.reposition()
        self.window.focus_force()
        self.entry.focus_set()

    def toggle_settings(self):
        self._showing_settings = not self._showing_settings
        if self._showing_settings:
            for key, variable in self.fields.items():
                variable.set(str(self.settings[key]))
            self.size.set(str(self.settings["sprite_size"]))
            self.sound.set(self.settings["sound"])
            self.agent_enabled.set(self.settings["agent_enabled"])
            self.music_sync.set(self.settings["music_with_pomodoro"])
            self.settings_error.config(text="")
        self._show_page()
        self.reposition()

    def show_settings(self):
        if not self._showing_settings:
            self.toggle_settings()

    def _show_page(self):
        shown, hidden = (self.settings_frame, self.main)
        if not self._showing_settings:
            shown, hidden = hidden, shown
        hidden.pack_forget()
        shown.pack(fill="x", padx=self.padding, pady=(self.gap, self.padding))
        self.title.config(text="Ajustes" if self._showing_settings else "Desktop Buddy")
        self.settings_button.config(text="Voltar" if self._showing_settings else "Ajustes")

    def _resize(self):
        if self.visible:
            self.reposition()

    def _select_tab(self, key):
        self.show_page(key)
        if key != "focus":
            self.actions(f"{key}_opened")

    def show_page(self, key):
        if self._showing_settings:
            self.toggle_settings()
        self.page = key
        pages = {"focus": self.focus_page, "tasks": self.tasks, "music": self.music}
        for name, page in pages.items():
            if name != key:
                page.pack_forget()
        pages[key].pack(fill="x")
        for name, button in self.tabs.items():
            button.config(fg=theme.ACCENT if name == key else theme.MUTED)
        self._resize()

    def render_tasks(self, **state):
        self.tasks.render(**state)
        self._resize()

    def render_music(self, **state):
        self.music.render(**state)
        self._resize()

    def clear_new_task(self, title):
        """Limpa só os campos que ainda mostram a tarefa recém-criada."""
        if self.tasks.new_title.get().strip() == title:
            self.tasks.new_title.set("")

    def refresh(self, timer, current_task=None):
        """Atualiza o tempo e só recria os botões quando a situação muda."""
        if current_task:
            self.current.config(text=f"Tarefa: {current_task}")
            if not self.current.winfo_manager():
                self.current.pack(pady=(0, self.gap), before=self.controls)
                self._resize()
        elif self.current.winfo_manager():
            self.current.pack_forget()
            self._resize()
        layout = (timer.phase, timer.paused, timer.timed, timer.cycle, timer.cycles,
                  self.settings["focus_minutes"], self.settings["break_minutes"])
        if timer.active:
            self.time.config(text=format_seconds(timer.display_seconds()))
        else:
            self.time.config(text=format_seconds(self.settings["focus_minutes"] * 60))
        if layout == self._layout:
            return
        self._layout = layout
        self.time.config(fg=self._time_color(timer))
        self.detail.config(text=self._describe(timer))
        self._build_controls(timer)
        if self.visible:
            self.reposition()

    def set_feedback(self, text, error=False):
        if text:
            self.feedback.config(text=text, fg=theme.ERROR if error else theme.MUTED)
            self.feedback.pack(fill="x", pady=(self.gap, 0))
        else:
            self.feedback.pack_forget()
        if self.visible:
            self.reposition()

    # Agente

    def ask_confirmation(self, question, accept, reject):
        self.close_confirmation()
        self.agent_status.pack_forget()
        box = self.confirmation = tk.Frame(self.agent_area, bg=theme.SURFACE)
        theme.label(
            box, question, bg=theme.SURFACE, wraplength=self.wrap - 16, justify="left", anchor="w"
        ).pack(fill="x", padx=8, pady=6)
        buttons = tk.Frame(box, bg=theme.SURFACE)
        buttons.pack(fill="x", padx=8, pady=(0, 6))
        self.confirm_button = theme.button(buttons, "Confirmar", accept, primary=True)
        self.confirm_button.pack(side="left", ipadx=8)
        self.reject_button = theme.button(buttons, "Recusar", reject, bg=theme.SURFACE_HOVER)
        self.reject_button.pack(side="left", padx=(self.gap, 0), ipadx=8)
        theme.button(
            buttons, "Cancelar tudo", lambda: self.actions("cancel_agent"),
            font=theme.FONT_SMALL, bg=theme.SURFACE, highlightbackground=theme.SURFACE,
        ).pack(side="right")
        box.pack(fill="x", pady=(self.gap, 0))
        self._resize()

    def close_confirmation(self):
        """Remove a pergunta e volta a mostrar que o agente está trabalhando."""
        if self.confirmation is None:
            return
        self.confirmation.destroy()
        self.confirmation = None
        if self.agent_active:
            self.agent_status.pack(fill="x", pady=(self.gap, 0))
        self._resize()

    def start_agent(self, request):
        self.clear_agent_steps()
        self.agent_active = True
        self.agent_request.config(text=f"Você: {request}")
        self.agent_area.pack(fill="x", pady=(self.gap, 0), after=self.entry)
        self.agent_status.pack(fill="x", pady=(self.gap, 0))
        if self.visible:
            self.reposition()

    def add_agent_step(self, message, ok):
        self._steps.append(f"{'✓' if ok else '✗'} {message}")
        self.agent_steps.config(text="\n".join(self._steps))
        self.agent_steps.pack(fill="x", after=self.agent_request)
        if self.visible:
            self.reposition()

    def finish_agent(self):
        self.agent_active = False
        self.close_confirmation()
        self.agent_status.pack_forget()
        if self.visible:
            self.reposition()

    def clear_agent_steps(self):
        self.close_confirmation()
        self._steps = []
        self.agent_steps.pack_forget()
        self.agent_status.pack_forget()
        self.agent_area.pack_forget()

    @staticmethod
    def _time_color(timer):
        if not timer.active:
            return theme.TEXT
        return theme.BREAK if timer.phase is Phase.BREAK else theme.FOCUS

    @staticmethod
    def _describe(timer):
        if not timer.active:
            return "Pronto para começar"
        if not timer.timed:
            text = "Foco livre"
        else:
            name = "Pausa" if timer.phase is Phase.BREAK else "Foco"
            total = f" de {timer.cycles}" if timer.cycles else ""
            text = f"{name} · ciclo {timer.cycle}{total}"
        return f"{text} · pausado" if timer.paused else text

    def _build_controls(self, timer):
        for child in self.controls.winfo_children():
            child.destroy()
        if not timer.active:
            preset = f"Pomodoro {self.settings['focus_minutes']}/{self.settings['break_minutes']}"
            buttons = [(preset, "start_pomodoro", True), ("Foco livre", "start_free_focus", False)]
        else:
            toggle = ("Continuar", "resume_focus") if timer.paused else ("Pausar", "pause_focus")
            buttons = [(*toggle, True)]
            if timer.timed:
                buttons += [("Pular", "skip_phase", False), ("+5 min", "extend_phase", False)]
            buttons.append(("Parar", "stop_focus", False))

        for column in range(4):
            self.controls.columnconfigure(column, weight=0, uniform="")
        for column, (text, action, primary) in enumerate(buttons):
            arguments = {"minutes": 5} if action == "extend_phase" else {}
            command = lambda a=action, values=arguments: self.actions(a, **values)
            theme.button(self.controls, text, command, primary=primary).grid(
                row=0, column=column, sticky="ew", padx=(0 if column == 0 else self.gap, 0), ipady=3
            )
            self.controls.columnconfigure(column, weight=1)

    # Eventos

    def _update_placeholder(self):
        if self.entry_text.get():
            self.placeholder.place_forget()
        else:
            # Deslocado para não esconder o cursor.
            self.placeholder.place(x=5, rely=0.5, anchor="w")

    def _submit(self, _event):
        text = self.entry.get()
        if not text.strip():
            return
        if self.actions("command", text=text):
            self.entry.delete(0, tk.END)

    def _save_settings(self):
        changes = {
            "sound": self.sound.get(),
            "agent_enabled": self.agent_enabled.get(),
            "music_with_pomodoro": self.music_sync.get(),
            "sprite_size": int(self.size.get()),
        }
        for key, variable in self.fields.items():
            minimum, maximum = LIMITS[key]
            text = variable.get().strip()
            if not text.isdecimal() or not minimum <= int(text) <= maximum:
                self.settings_error.config(text=f"{SETTING_LABELS[key]}: de {minimum} a {maximum}.")
                self.reposition()
                return
            changes[key] = int(text)
        self.actions("save_settings", **changes)
