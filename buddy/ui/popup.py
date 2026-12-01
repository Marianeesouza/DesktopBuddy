"""Base das janelas que abrem ao lado do bonequinho."""

import tkinter as tk

from buddy.ui import theme
from buddy.winapi import clamp, work_area


class Popup:
    def __init__(self, root, width):
        self.root = root
        self.width = width
        self.window = tk.Toplevel(root)
        self.window.withdraw()
        self.window.overrideredirect(True)
        self.window.attributes("-topmost", True)
        self.window.config(bg=theme.BORDER)
        self.body = tk.Frame(self.window, bg=theme.BACKGROUND)
        self.body.pack(fill="both", expand=True, padx=1, pady=1)

    @property
    def visible(self):
        return self.window.state() != "withdrawn"

    def hide(self):
        self.window.withdraw()

    def reposition(self):
        """Fica ao lado do bonequinho, do lado em que couber na tela."""
        self.window.update_idletasks()
        height = self.window.winfo_reqheight()
        anchor_x, anchor_y = self.root.winfo_x(), self.root.winfo_y()
        anchor_width, anchor_height = self.root.winfo_width(), self.root.winfo_height()
        screen = (0, 0, self.root.winfo_screenwidth(), self.root.winfo_screenheight())
        area = work_area(anchor_x + anchor_width // 2, anchor_y + anchor_height // 2, screen)

        x = anchor_x - self.width - 4
        if x < area[0]:
            x = anchor_x + anchor_width + 4
        y = anchor_y + anchor_height - height
        x, y = clamp(x, y, self.width, height, area)
        self.window.geometry(f"{self.width}x{height}+{x}+{y}")
