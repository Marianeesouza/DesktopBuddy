"""Lista que cresce até um limite e depois rola."""

import tkinter as tk

from buddy.ui import theme


class ScrollList(tk.Frame):
    def __init__(self, parent, max_height):
        super().__init__(parent, bg=theme.BACKGROUND)
        self.max_height = max_height
        self.canvas = tk.Canvas(self, bg=theme.BACKGROUND, highlightthickness=0, height=1)
        self.scrollbar = tk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.scrollbar.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        self.rows = tk.Frame(self.canvas, bg=theme.BACKGROUND)
        window = self.canvas.create_window((0, 0), window=self.rows, anchor="nw")
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(window, width=e.width))
        # A roda do mouse só rola a lista enquanto o ponteiro está sobre ela.
        self.bind("<Enter>", lambda _e: self.canvas.bind_all("<MouseWheel>", self._scroll))
        self.bind("<Leave>", lambda _e: self.canvas.unbind_all("<MouseWheel>"))

    def clear(self):
        for child in self.rows.winfo_children():
            child.destroy()

    def to_top(self):
        self.canvas.yview_moveto(0)

    def fit(self):
        """Ajusta a altura depois de as linhas mudarem."""
        self.rows.update_idletasks()
        height = self.rows.winfo_reqheight() if self.rows.winfo_children() else 1
        self.canvas.config(height=min(height, self.max_height), scrollregion=(0, 0, 0, height))
        if height > self.max_height:
            self.scrollbar.pack(side="right", fill="y", before=self.canvas)
        else:
            self.scrollbar.pack_forget()
            self.to_top()

    def _scroll(self, event):
        if self.rows.winfo_reqheight() > self.max_height:
            self.canvas.yview_scroll(int(-event.delta / 120), "units")
