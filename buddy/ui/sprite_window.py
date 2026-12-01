"""A janela do bonequinho: tamanho fixo, sem bordas e arrastável."""

import tkinter as tk

from buddy.ui import theme
from buddy.winapi import clamp, work_area

DRAG_THRESHOLD = 4


class SpriteWindow:
    def __init__(self, root, store, size, scale, on_click, on_menu, on_moved):
        self.window = root
        self.store = store
        self.width = size
        self.height = size + round(28 * scale)  # espaço para o tempo
        self._on_click = on_click
        self._on_moved = on_moved
        self._sprite = None
        self._frames = []
        self._index = 0
        self._animation = None
        self._press = None
        self._dragged = False

        root.overrideredirect(True)
        root.attributes("-topmost", True)
        root.attributes("-transparentcolor", theme.KEY_COLOR)
        root.config(bg=theme.KEY_COLOR)

        self.image = tk.Label(root, bg=theme.KEY_COLOR, bd=0, cursor="hand2")
        self.image.place(x=0, y=0, width=size, height=size)
        self.badge = tk.Label(
            root, bg=theme.BACKGROUND, fg=theme.TEXT, font=theme.FONT_BOLD, bd=0, padx=10, pady=1
        )

        for widget in (self.image, self.badge):
            widget.bind("<ButtonPress-1>", self._start_press)
            widget.bind("<B1-Motion>", self._drag)
            widget.bind("<ButtonRelease-1>", self._release)
            widget.bind("<Button-3>", on_menu)

    def place(self, position):
        """Posiciona no lugar salvo ou no canto inferior direito, sempre visível."""
        screen = (0, 0, self.window.winfo_screenwidth(), self.window.winfo_screenheight())
        if position:
            x, y = position
            area = work_area(x + self.width // 2, y + self.height // 2, screen)
        else:
            area = work_area(screen[2] - 1, screen[3] - 1, screen)
            x, y = area[2] - self.width - 20, area[3] - self.height - 10
        x, y = clamp(x, y, self.width, self.height, area)
        self.window.geometry(f"{self.width}x{self.height}+{x}+{y}")

    def show(self, name):
        if name == self._sprite:
            return
        self._sprite = name
        self._frames = self.store.frames(name)
        self._index = 0
        if self._animation:
            self.window.after_cancel(self._animation)
        self._animate()

    def set_badge(self, text, color=theme.FOCUS):
        if text:
            self.badge.config(text=text, fg=color)
            self.badge.place(relx=0.5, y=self.width + 2, anchor="n")
        else:
            self.badge.place_forget()

    def destroy(self):
        """Remove os componentes; a janela em si continua existindo."""
        if self._animation:
            self.window.after_cancel(self._animation)
        self.image.destroy()
        self.badge.destroy()

    def _animate(self):
        frame, duration = self._frames[self._index]
        self.image.config(image=frame)
        if len(self._frames) > 1:
            self._index = (self._index + 1) % len(self._frames)
            self._animation = self.window.after(duration, self._animate)
        else:
            self._animation = None

    def _start_press(self, event):
        self._press = (
            event.x_root,
            event.y_root,
            self.window.winfo_x(),
            self.window.winfo_y(),
        )
        self._dragged = False

    def _drag(self, event):
        if not self._press:
            return
        start_x, start_y, window_x, window_y = self._press
        dx, dy = event.x_root - start_x, event.y_root - start_y
        if not self._dragged and max(abs(dx), abs(dy)) <= DRAG_THRESHOLD:
            return
        self._dragged = True
        self.window.geometry(f"+{window_x + dx}+{window_y + dy}")
        self._on_moved(finished=False)

    def _release(self, _event):
        if not self._press:
            return
        self._press = None
        if self._dragged:
            self._on_moved(finished=True)
        else:
            self._on_click()
