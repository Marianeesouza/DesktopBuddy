"""Aviso curto que aparece ao lado do bonequinho e some sozinho."""

from buddy.ui import theme
from buddy.ui.popup import Popup

DURATION_MS = 7000


class Toast(Popup):
    def __init__(self, root, width, scale, on_close):
        super().__init__(root, width)
        self._on_close = on_close
        self._timeout = None
        padding = round(14 * scale)
        self.message = theme.label(
            self.body,
            wraplength=width - 2 * padding,
            justify="left",
            anchor="w",
            cursor="hand2",
        )
        self.message.pack(fill="x", padx=padding, pady=padding)
        self.message.bind("<Button-1>", lambda _event: self.dismiss())

    def display(self, text):
        self._cancel_timeout()
        self.message.config(text=text)
        self.window.deiconify()
        self.reposition()
        self._timeout = self.root.after(DURATION_MS, self.dismiss)

    def dismiss(self):
        self._cancel_timeout()
        if self.visible:
            self.hide()
            self._on_close()

    def _cancel_timeout(self):
        if self._timeout:
            self.root.after_cancel(self._timeout)
            self._timeout = None
