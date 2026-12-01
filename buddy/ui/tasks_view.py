"""Aba de tarefas: filtros, lista rolável e criação rápida."""

import datetime
import tkinter as tk

from buddy.ui import theme

VIEWS = (("hoje", "Hoje"), ("backlog", "Backlog"), ("abertas", "Abertas"))
LIST_HEIGHT = 260
CONFIRM_MS = 3000


class TasksView(tk.Frame):
    def __init__(self, parent, width, scale, actions, on_resize):
        super().__init__(parent, bg=theme.BACKGROUND)
        self.actions = actions
        self.on_resize = on_resize
        self.gap = round(6 * scale)
        self.max_height = round(LIST_HEIGHT * scale)
        self.wrap = width - round(34 * scale)
        self.filter = "hoje"
        self._signature = None
        self._build_filters()
        self._build_list()
        self._build_creator()

    def _build_filters(self):
        bar = tk.Frame(self, bg=theme.BACKGROUND)
        bar.pack(fill="x")
        self.filter_buttons = {}
        for key, label in VIEWS:
            button = theme.button(bar, label, lambda k=key: self._choose(k), font=theme.FONT_SMALL)
            button.pack(side="left", padx=(0, self.gap), ipadx=4)
            self.filter_buttons[key] = button
        self.refresh_button = theme.button(
            bar, "Atualizar", lambda: self.actions("tasks_refresh"), font=theme.FONT_SMALL
        )
        self.refresh_button.pack(side="right", ipadx=4)
        self.status = theme.label(
            self, font=theme.FONT_SMALL, fg=theme.MUTED, wraplength=self.wrap, justify="left", anchor="w"
        )
        self.status.pack(fill="x", pady=(self.gap, 0))

    def _build_list(self):
        area = tk.Frame(self, bg=theme.BACKGROUND)
        area.pack(fill="x", pady=(self.gap, 0))
        self.canvas = tk.Canvas(area, bg=theme.BACKGROUND, highlightthickness=0, height=1)
        self.scrollbar = tk.Scrollbar(area, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.scrollbar.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        self.rows = tk.Frame(self.canvas, bg=theme.BACKGROUND)
        window = self.canvas.create_window((0, 0), window=self.rows, anchor="nw")
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(window, width=e.width))
        # A roda do mouse só rola a lista enquanto o ponteiro está sobre ela.
        area.bind("<Enter>", lambda _e: self.canvas.bind_all("<MouseWheel>", self._scroll))
        area.bind("<Leave>", lambda _e: self.canvas.unbind_all("<MouseWheel>"))

    def _build_creator(self):
        row = tk.Frame(self, bg=theme.BACKGROUND)
        row.pack(fill="x", pady=(self.gap, 0))
        self.new_title = tk.StringVar()
        entry = tk.Entry(
            row, textvariable=self.new_title, font=theme.FONT, bg=theme.SURFACE, fg=theme.TEXT,
            insertbackground=theme.TEXT, relief="flat", highlightthickness=1,
            highlightbackground=theme.BORDER, highlightcolor=theme.ACCENT,
        )
        entry.bind("<Return>", lambda _event: self._create())
        self.create_button = theme.button(row, "+ Criar", self._create, font=theme.FONT_SMALL)
        self.create_button.pack(side="right", padx=(self.gap, 0), ipadx=4)
        entry.pack(side="left", fill="x", expand=True, ipady=3)

    # Exibição

    def render(self, tasks, status, loading, pending, creating, current_id):
        self.status.config(text=status)
        self.refresh_button.config(state="disabled" if loading else "normal")
        self.create_button.config(state="disabled" if creating else "normal")
        for key, button in self.filter_buttons.items():
            button.config(fg=theme.ACCENT if key == self.filter else theme.MUTED)

        signature = (self.filter, tuple(tasks), frozenset(pending), current_id, loading)
        if signature == self._signature:
            return
        self._signature = signature
        for child in self.rows.winfo_children():
            child.destroy()
        for task in tasks:
            self._row(task, task.id in pending, task.id == current_id)
        if not tasks:
            empty = "Carregando…" if loading else "Nenhuma tarefa aqui."
            theme.label(self.rows, empty, font=theme.FONT_SMALL, fg=theme.MUTED).pack(pady=self.gap)
        self._fit()

    def _row(self, task, pending, current):
        row = tk.Frame(self.rows, bg=theme.SURFACE)
        row.pack(fill="x", pady=(0, self.gap))
        style = {"bg": theme.SURFACE, "anchor": "w", "justify": "left", "wraplength": self.wrap - 16}
        theme.label(row, task.title, **style).pack(fill="x", padx=8, pady=(4, 0))
        details = [task.priority, task.status, task.reference, self._short_date(task.date)]
        theme.label(
            row, " · ".join(filter(None, details)), font=theme.FONT_SMALL,
            fg=theme.FOCUS if current else theme.MUTED, **{k: v for k, v in style.items()},
        ).pack(fill="x", padx=8)

        buttons = tk.Frame(row, bg=theme.SURFACE)
        buttons.pack(fill="x", padx=4, pady=(2, 4))
        small = {"font": theme.FONT_SMALL, "bg": theme.SURFACE_HOVER, "highlightbackground": theme.SURFACE}
        if pending:
            theme.label(buttons, "Salvando…", font=theme.FONT_SMALL, fg=theme.ACCENT, bg=theme.SURFACE).pack(
                side="left", padx=4
            )
        else:
            theme.button(
                buttons, "Em foco" if current else "▶ Iniciar",
                lambda: self.actions("task_start", task_id=task.id), **small,
            ).pack(side="left", padx=(0, 4), ipadx=3)
            done = theme.button(buttons, "✓ Concluir", lambda: None, **small)
            done.config(command=lambda: self._confirm_done(done, task.id))
            done.pack(side="left", ipadx=3)
        if task.url:
            theme.button(buttons, "Abrir", lambda: self.actions("task_open", task_id=task.id), **small).pack(
                side="right", ipadx=3
            )

    def _confirm_done(self, button, task_id):
        """Dois cliques, para uma tarefa não ser concluída sem querer."""
        if button.cget("text") == "Confirmar?":
            self.actions("task_complete", task_id=task_id)
            return
        button.config(text="Confirmar?")

        def reset():
            if button.winfo_exists():
                button.config(text="✓ Concluir")

        self.after(CONFIRM_MS, reset)

    def _fit(self):
        """A lista cresce até um limite; depois disso, rola."""
        self.rows.update_idletasks()
        height = self.rows.winfo_reqheight()
        self.canvas.config(height=min(height, self.max_height), scrollregion=(0, 0, 0, height))
        if height > self.max_height:
            self.scrollbar.pack(side="right", fill="y", before=self.canvas)
        else:
            self.scrollbar.pack_forget()
            self.canvas.yview_moveto(0)
        self.on_resize()

    @staticmethod
    def _short_date(value):
        if not value:
            return None
        try:
            parsed = datetime.date.fromisoformat(value)
        except ValueError:
            return value
        late = " (atrasada)" if parsed < datetime.date.today() else ""
        return f"{parsed:%d/%m/%Y}{late}"

    # Eventos

    def _choose(self, key):
        self.filter = key
        self.canvas.yview_moveto(0)
        self.actions("tasks_changed")

    def _scroll(self, event):
        if self.rows.winfo_reqheight() > self.max_height:
            self.canvas.yview_scroll(int(-event.delta / 120), "units")

    def _create(self):
        title = self.new_title.get().strip()
        if title and str(self.create_button["state"]) != "disabled":
            self.actions("task_create", title=title)
