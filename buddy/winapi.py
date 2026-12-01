"""Chamadas diretas ao Windows que o Tkinter não oferece."""

import ctypes
import sys
from ctypes import wintypes

IS_WINDOWS = sys.platform == "win32"
MEDIA_KEYS = {"play_pause": 0xB3, "next": 0xB0, "previous": 0xB1}


class _MonitorInfo(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("rcMonitor", wintypes.RECT),
        ("rcWork", wintypes.RECT),
        ("dwFlags", wintypes.DWORD),
    ]


def enable_dpi_awareness():
    """Evita que o Windows estique (e borre) a janela. Chamar antes do Tk."""
    if not IS_WINDOWS:
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except (AttributeError, OSError):
        pass


def press_media_key(name):
    """Simula uma tecla de mídia; o Windows a entrega ao tocador ativo."""
    if IS_WINDOWS:
        code = MEDIA_KEYS[name]
        ctypes.windll.user32.keybd_event(code, 0, 0, 0)
        ctypes.windll.user32.keybd_event(code, 0, 2, 0)  # soltar


def work_area(x, y, fallback):
    """Área útil (sem a barra de tarefas) do monitor mais próximo do ponto."""
    if not IS_WINDOWS:
        return fallback
    user32 = ctypes.windll.user32
    user32.MonitorFromPoint.argtypes = [wintypes.POINT, wintypes.DWORD]
    user32.MonitorFromPoint.restype = wintypes.HANDLE
    user32.GetMonitorInfoW.argtypes = [wintypes.HANDLE, ctypes.POINTER(_MonitorInfo)]
    monitor = user32.MonitorFromPoint(wintypes.POINT(x, y), 2)  # mais próximo
    info = _MonitorInfo()
    info.cbSize = ctypes.sizeof(info)
    if not user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
        return fallback
    area = info.rcWork
    return area.left, area.top, area.right, area.bottom


def clamp(x, y, width, height, area):
    left, top, right, bottom = area
    return (
        max(left, min(x, right - width)),
        max(top, min(y, bottom - height)),
    )
