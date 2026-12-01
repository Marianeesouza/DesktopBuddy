"""Carrega cada GIF uma única vez e guarda os quadros prontos."""

from PIL import Image, ImageTk

from buddy.config import PROJECT_ROOT


def snap_size(pixels):
    """A arte é uma grade de 32x32. Múltiplos de 32 mantêm os pixels iguais."""
    return max(1, round(pixels / 32)) * 32


class SpriteStore:
    def __init__(self, paths, size, key_color):
        self._paths = paths
        self._size = size
        self._key_color = key_color
        self._cache = {}

    def frames(self, name):
        """Lista de (imagem, duração em ms)."""
        path = PROJECT_ROOT / self._paths[name]
        if path not in self._cache:
            self._cache[path] = self._load(path)
        return self._cache[path]

    def _load(self, path):
        frames = []
        with Image.open(path) as image:
            for index in range(getattr(image, "n_frames", 1)):
                image.seek(index)
                duration = image.info.get("duration") or 100
                sprite = image.convert("RGBA").resize((self._size, self._size), Image.NEAREST)
                # A janela torna a cor-chave transparente.
                flat = Image.new("RGB", sprite.size, self._key_color)
                flat.paste(sprite, mask=sprite.getchannel("A"))
                frames.append((ImageTk.PhotoImage(flat), duration))
        return frames
