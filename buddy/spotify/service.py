"""Operações do Spotify.

`listing`, `playing` e `playlists` são imutáveis e trocados de uma vez, então
a interface os lê sem trava. Os métodos que usam a rede pegam a trava e não
devem ser chamados na thread da interface. Nada disso é salvo em disco.
"""

import os
import threading
import time
from dataclasses import dataclass

from buddy.spotify import SpotifyError

PAGE = 10  # limite atual da busca em apps em modo de desenvolvimento
SEARCH_TYPES = {"musica": "track", "artista": "artist", "album": "album", "playlist": "playlist"}
VIEWS = ("tocando", "fila", "minhas_playlists", "recentes", "mais_ouvidas", "aparelhos")
REPEAT = {"desligado": "off", "faixa": "track", "lista": "context"}


@dataclass(frozen=True)
class Item:
    kind: str  # track, artist, album, playlist ou device
    id: str
    name: str
    detail: str = ""
    uri: str = ""
    url: str = ""
    editable: bool = False  # playlist própria ou colaborativa


@dataclass(frozen=True)
class Listing:
    title: str = ""
    items: tuple = ()


@dataclass(frozen=True)
class Playing:
    item: Item | None = None
    is_playing: bool = False
    volume: int | None = None
    shuffle: bool = False
    repeat: str = "off"
    device: str = ""


def parse_item(data, user_id=None):
    """Converte um objeto da API; devolve None para entradas vazias."""
    if not data or not data.get("uri") or not data.get("name"):
        return None
    kind = data.get("type", "track")
    artists = ", ".join(a["name"] for a in data.get("artists") or [])
    owner = data.get("owner") or {}
    detail = {
        "track": artists,
        "album": artists,
        "artist": "Artista",
        "playlist": owner.get("display_name") or "Playlist",
    }.get(kind, "")
    return Item(
        kind=kind,
        id=data.get("id") or "",
        name=data["name"],
        detail=detail,
        uri=data["uri"],
        url=(data.get("external_urls") or {}).get("spotify", ""),
        editable=bool(data.get("collaborative")) or (user_id is not None and owner.get("id") == user_id),
    )


def parse_items(values, user_id=None):
    return tuple(filter(None, (parse_item(v, user_id) for v in values or [])))


def _open_spotify():
    os.startfile("spotify:")


class SpotifyService:
    def __init__(self, auth, open_app=_open_spotify, sleep=time.sleep):
        """`auth.client()` devolve um cliente spotipy; `auth.connected()` diz se há login."""
        self.auth = auth
        self._open_app = open_app
        self._sleep = sleep
        self._lock = threading.RLock()
        self._user_id = None
        self.clear()

    def clear(self):
        self.listing = Listing()
        self.playing = None
        self.playlists = None
        self.paused_for_break = False
        self._user_id = None

    def connected(self):
        return self.auth.connected()

    @property
    def is_playing(self):
        return bool(self.playing and self.playing.is_playing)

    # Consultas

    def search(self, query, kind="musica", page=1):
        spotify_type = SEARCH_TYPES[kind]
        result = self._call(
            lambda sp: sp.search(q=query, type=spotify_type, limit=PAGE, offset=(page - 1) * PAGE)
        )
        items = parse_items(result[f"{spotify_type}s"]["items"])
        self.listing = Listing(f"Busca: {query}", items)
        return items

    def show(self, view):
        if view == "tocando":
            self.refresh_playing()
            current = self.playing.item if self.playing else None
            self.listing = Listing("Tocando agora", (current,) if current else ())
        elif view == "fila":
            queue = self._call(lambda sp: sp.queue())
            self.listing = Listing("Fila", parse_items(queue.get("queue"))[:20])
        elif view == "minhas_playlists":
            self.listing = Listing("Suas playlists", self.load_playlists())
        elif view == "recentes":
            recent = self._call(lambda sp: sp.current_user_recently_played(limit=20))
            self.listing = Listing("Tocadas recentemente", parse_items(i["track"] for i in recent["items"]))
        elif view == "mais_ouvidas":
            top = self._call(lambda sp: sp.current_user_top_tracks(limit=20, time_range="short_term"))
            self.listing = Listing("Mais ouvidas nas últimas semanas", parse_items(top["items"]))
        elif view == "aparelhos":
            self.listing = Listing("Aparelhos", tuple(self._devices()))
        return self.listing.items

    def load_playlists(self):
        with self._lock:
            if self._user_id is None:
                self._user_id = self._call(lambda sp: sp.current_user())["id"]
            found, offset = [], 0
            while offset < 500:
                page = self._call(lambda sp: sp.current_user_playlists(limit=50, offset=offset))
                found += parse_items(page["items"], self._user_id)
                if not page.get("next"):
                    break
                offset += 50
            self.playlists = tuple(found)
            return self.playlists

    def show_playlist_tracks(self, playlist):
        if not playlist.editable:
            raise SpotifyError("O Spotify só mostra as faixas de playlists suas ou colaborativas.")
        data = self._call(lambda sp: sp.playlist_items(playlist.id, limit=50, additional_types=("track",)))
        # O campo da faixa mudou de nome em 2026; aceita os dois.
        tracks = (entry.get("item") or entry.get("track") for entry in data["items"])
        self.listing = Listing(f"Faixas de {playlist.name}", parse_items(tracks))
        return self.listing.items

    def refresh_playing(self):
        data = self._call(lambda sp: sp.current_playback())
        if not data:
            self.playing = Playing()
        else:
            device = data.get("device") or {}
            self.playing = Playing(
                item=parse_item(data.get("item")),
                is_playing=bool(data.get("is_playing")),
                volume=device.get("volume_percent"),
                shuffle=bool(data.get("shuffle_state")),
                repeat=data.get("repeat_state") or "off",
                device=device.get("name") or "",
            )
        return self.playing

    # Reprodução

    def play(self, item):
        if item.kind == "device":
            raise SpotifyError("Isso é um aparelho, não algo para tocar.")
        target = {"uris": [item.uri]} if item.kind == "track" else {"context_uri": item.uri}
        self.play_uri(**target)

    def play_uri(self, **target):
        with self._lock:
            device = self._device_id()
            self._call(lambda sp: sp.start_playback(device_id=device, **target))
            self.paused_for_break = False
            self._settle()

    def resume(self):
        with self._lock:
            if self.refresh_playing().is_playing:
                return False
            self.play_uri()
            return True

    def pause(self):
        """Retorna False se já não havia nada tocando."""
        with self._lock:
            self.paused_for_break = False
            if not self.refresh_playing().is_playing:
                return False
            self._call(lambda sp: sp.pause_playback())
            self._settle()
            return True

    def pause_for_break(self):
        with self._lock:
            paused = self.pause()
            self.paused_for_break = paused
            return paused

    def resume_after_break(self):
        """Só retoma a música que o próprio intervalo pausou."""
        with self._lock:
            if not self.paused_for_break:
                return False
            return self.resume()

    def next(self):
        self._control(lambda sp: sp.next_track())

    def previous(self):
        self._control(lambda sp: sp.previous_track())

    def set_volume(self, percent):
        self._control(lambda sp: sp.volume(percent))

    def set_shuffle(self, enabled):
        self._control(lambda sp: sp.shuffle(enabled))

    def set_repeat(self, mode):
        self._control(lambda sp: sp.repeat(REPEAT[mode]))

    def add_to_queue(self, item):
        if item.kind != "track":
            raise SpotifyError("Só músicas podem entrar na fila.")
        with self._lock:
            device = self._device_id()
            self._call(lambda sp: sp.add_to_queue(item.uri, device_id=device))

    def use_device(self, device):
        if device.kind != "device":
            raise SpotifyError("Escolha um item da lista de aparelhos.")
        self._control(lambda sp: sp.transfer_playback(device.id, force_play=self.is_playing))

    # Biblioteca (alteram a conta)

    def create_playlist(self, name):
        created = self._call(lambda sp: sp.current_user_playlist_create(name, public=False))
        self.playlists = None
        return parse_item(created)

    def add_to_playlist(self, playlist, track):
        self._call(lambda sp: sp.playlist_add_items(playlist.id, [track.uri]))

    def save_track(self, track):
        self._call(lambda sp: sp.current_user_saved_tracks_add([track.uri]))

    # Internos

    def _control(self, operation):
        with self._lock:
            self._call(operation)
            self._settle()

    def _settle(self):
        """Espera o Spotify aplicar a mudança e relê o estado, sem falhar a ação."""
        self._sleep(0.6)
        try:
            self.refresh_playing()
        except SpotifyError:
            pass

    def _devices(self):
        found = self._call(lambda sp: sp.devices())["devices"]
        return [
            Item("device", d["id"], d["name"], f"{d['type']}{' · em uso' if d['is_active'] else ''}")
            for d in found
            if d.get("id") and not d.get("is_restricted")
        ]

    def _device_id(self):
        """O aparelho em uso; senão o computador, abrindo o Spotify se preciso."""
        for attempt in range(12):
            found = self._call(lambda sp: sp.devices())["devices"]
            usable = [d for d in found if d.get("id") and not d.get("is_restricted")]
            chosen = next((d for d in usable if d.get("is_active")), None) or next(
                (d for d in usable if d.get("type") == "Computer"), None
            )
            if chosen:
                return chosen["id"]
            if attempt == 0:
                try:
                    self._open_app()
                except OSError:
                    break
            self._sleep(1)
        raise SpotifyError("Nenhum aparelho disponível. Abra o Spotify e tente de novo.")

    def _call(self, operation):
        with self._lock:
            client = self.auth.client()
            from spotipy.exceptions import SpotifyException

            try:
                return operation(client)
            except SpotifyException as error:
                raise SpotifyError(self._explain(error)) from None
            except OSError:  # inclui os erros de rede do requests
                raise SpotifyError("Não consegui falar com o Spotify. Verifique a internet.") from None

    @staticmethod
    def _explain(error):
        status = error.http_status
        if status == 401:
            return "O login do Spotify expirou. Conecte de novo."
        if status == 403:
            return (
                "O Spotify recusou. Pode faltar Premium, a conta não estar liberada no app "
                "ou a ação não valer agora."
            )
        if status == 404:
            return "O Spotify não encontrou o aparelho ou o item. Abra o Spotify e tente de novo."
        if status == 429:
            return "Muitos pedidos ao Spotify. Aguarde um pouco."
        return f"O Spotify devolveu o erro {status}."
