"""Configuração do projeto (config.json) e preferências do usuário.

`config.json` traz os padrões e é versionado. O que o usuário muda pela
interface vai para `%APPDATA%\\DesktopBuddy\\settings.json`.
"""

import json
import os
import re
from pathlib import Path

from buddy.commands import MAX_BREAK, MAX_CYCLES, MAX_WORK

PROJECT_ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = PROJECT_ROOT / "config.json"

# nome: (mínimo, máximo)
LIMITS = {
    "focus_minutes": (1, MAX_WORK),
    "break_minutes": (0, MAX_BREAK),
    "cycles": (0, MAX_CYCLES),
}
SPRITE_SIZES = (128, 160, 192, 256)


def data_dir():
    override = os.environ.get("DESKTOPBUDDY_DATA_DIR")
    if override:
        return Path(override)
    return Path(os.environ.get("APPDATA", Path.home())) / "DesktopBuddy"


def load_config(path=CONFIG_PATH):
    with open(path, encoding="utf-8") as file:
        return json.load(file)


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


class Settings:
    def __init__(self, defaults, path=None):
        self.path = Path(path) if path else data_dir() / "settings.json"
        self.values = {
            "focus_minutes": 25,
            "break_minutes": 5,
            "cycles": 4,
            "sprite_size": 192,
            "sound": True,
            "agent_enabled": True,
            "music_with_pomodoro": False,
            "focus_playlist": "",
            "position": None,
        }
        self._apply(defaults)
        self._apply(self._read())

    def __getitem__(self, key):
        return self.values[key]

    def _read(self):
        try:
            with open(self.path, encoding="utf-8") as file:
                return json.load(file)
        except (OSError, ValueError):
            return {}

    def _apply(self, data):
        """Copia só os valores válidos, para um arquivo ruim não quebrar o app."""
        if not isinstance(data, dict):
            return
        for key, (minimum, maximum) in LIMITS.items():
            value = data.get(key)
            if _is_int(value) and minimum <= value <= maximum:
                self.values[key] = value
        if data.get("sprite_size") in SPRITE_SIZES:
            self.values["sprite_size"] = data["sprite_size"]
        for key in ("sound", "agent_enabled", "music_with_pomodoro"):
            if isinstance(data.get(key), bool):
                self.values[key] = data[key]
        playlist = data.get("focus_playlist")
        if isinstance(playlist, str) and (
            not playlist or re.fullmatch(r"spotify:playlist:[A-Za-z0-9]{10,40}", playlist)
        ):
            self.values["focus_playlist"] = playlist
        position = data.get("position")
        if isinstance(position, list) and len(position) == 2 and all(map(_is_int, position)):
            self.values["position"] = position

    def update(self, **changes):
        self._apply(changes)
        self.save()

    def save(self):
        """Grava de forma atômica. Retorna False se o disco recusar."""
        temporary = self.path.with_suffix(".tmp")
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temporary.write_text(json.dumps(self.values, indent=2), encoding="utf-8")
            os.replace(temporary, self.path)
        except OSError as error:
            print(f"Não foi possível salvar as preferências: {error}")
            return False
        return True
