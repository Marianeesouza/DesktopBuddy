"""Cores, fontes e componentes do visual plano e escuro."""

import tkinter as tk

KEY_COLOR = "#ff00fe"  # vira transparente; não aparece nos sprites

BACKGROUND = "#1c1b22"
SURFACE = "#2b2a33"
SURFACE_HOVER = "#3a3945"
BORDER = "#45434f"
TEXT = "#f2f1f6"
MUTED = "#a5a2b3"
ACCENT = "#8b7cf6"
ACCENT_HOVER = "#a094f8"
ACCENT_TEXT = "#14121c"
FOCUS = "#f2a65a"
BREAK = "#6fcf97"
ERROR = "#ff8a8a"

FONT = ("Segoe UI", 10)
FONT_SMALL = ("Segoe UI", 9)
FONT_BOLD = ("Segoe UI Semibold", 10)
FONT_TIMER = ("Segoe UI Light", 30)


def button(parent, text, command, primary=False, **options):
    normal = ACCENT if primary else SURFACE
    hover = ACCENT_HOVER if primary else SURFACE_HOVER
    foreground = ACCENT_TEXT if primary else TEXT
    style = {
        "font": FONT_BOLD if primary else FONT,
        "bg": normal,
        "fg": foreground,
        "activebackground": hover,
        "activeforeground": foreground,
        "relief": "flat",
        "bd": 0,
        "cursor": "hand2",
        "highlightthickness": 1,
        "highlightbackground": normal,
        "highlightcolor": TEXT,
    }
    style.update(options)
    widget = tk.Button(parent, text=text, command=command, **style)
    resting = style["bg"]
    widget.bind("<Enter>", lambda _event: widget.config(bg=hover))
    widget.bind("<Leave>", lambda _event: widget.config(bg=resting))
    widget.bind("<Return>", lambda _event: widget.invoke())
    return widget


def label(parent, text="", **options):
    style = {"font": FONT, "bg": BACKGROUND, "fg": TEXT}
    style.update(options)
    return tk.Label(parent, text=text, **style)
