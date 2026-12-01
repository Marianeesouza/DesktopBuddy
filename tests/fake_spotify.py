"""Um Spotify em memória com os métodos do spotipy que o app usa.

Todos os textos que viriam do Spotify carregam o marcador SECRET, para os
testes conferirem que nenhum deles chega ao agente.
"""

from spotipy.exceptions import SpotifyException

SECRET = "XPTO"
ME = "usuario-teste"


def obj(kind, number, name=None, **extra):
    identifier = f"{kind}{number:018d}"
    return {
        "type": kind,
        "id": identifier,
        "uri": f"spotify:{kind}:{identifier}",
        "name": name or f"{SECRET} {kind} {number}",
        "external_urls": {"spotify": f"https://open.spotify.com/{kind}/{identifier}"},
        **extra,
    }


def track(number):
    return obj("track", number, artists=[{"name": f"{SECRET} artista {number}"}])


def playlist(number, name=None, owner=ME):
    return obj("playlist", number, name, owner={"id": owner, "display_name": f"{SECRET} dono"})


class FakeAuth:
    def __init__(self, client):
        self._client = client
        self.logged_in = True

    def connected(self):
        return self.logged_in

    def configured(self):
        return True

    def client(self):
        return self._client

    def disconnect(self):
        self.logged_in = False


class FakeSpotify:
    def __init__(self):
        self.calls = []
        self.fail = {}  # método -> status HTTP
        self.playing = True
        self.current = track(1)
        self.device_list = [
            {"id": "pc", "name": f"{SECRET} PC", "type": "Computer", "is_active": True, "is_restricted": False}
        ]
        self.my_playlists = [playlist(1, f"{SECRET} Foco Profundo"), playlist(2, f"{SECRET} Treino"),
                             playlist(3, f"{SECRET} De outra pessoa", owner="outra")]

    def __getattribute__(self, name):
        attribute = object.__getattribute__(self, name)
        if name.startswith("_") or name in ("calls", "fail") or not callable(attribute):
            return attribute

        def recorded(*args, **kwargs):
            self.calls.append((name, args, kwargs))
            if name in self.fail:
                raise SpotifyException(self.fail[name], -1, f"{SECRET} detalhe do erro")
            return attribute(*args, **kwargs)

        return recorded

    def writes(self):
        names = {"current_user_playlist_create", "playlist_add_items", "current_user_saved_tracks_add"}
        return [c for c in self.calls if c[0] in names]

    def current_user(self):
        return {"id": ME}

    def search(self, q, limit, offset, type):
        make = {"track": track, "playlist": playlist}.get(type, lambda n: obj(type, n))
        return {f"{type}s": {"items": [make(11), None, make(12), make(13)]}}

    def devices(self):
        return {"devices": self.device_list}

    def current_playback(self):
        return {"is_playing": self.playing, "item": self.current, "shuffle_state": False,
                "repeat_state": "off", "device": {"name": f"{SECRET} PC", "volume_percent": 50}}

    def start_playback(self, device_id=None, uris=None, context_uri=None):
        self.playing = True

    def pause_playback(self):
        self.playing = False

    def next_track(self):
        pass

    def previous_track(self):
        pass

    def volume(self, percent):
        pass

    def shuffle(self, state):
        pass

    def repeat(self, state):
        pass

    def add_to_queue(self, uri, device_id=None):
        pass

    def transfer_playback(self, device_id, force_play=True):
        pass

    def queue(self):
        return {"queue": [track(21), track(22)]}

    def current_user_playlists(self, limit, offset):
        return {"items": self.my_playlists, "next": None}

    def playlist_items(self, playlist_id, limit, additional_types):
        return {"items": [{"item": track(31)}, {"track": track(32)}, {"item": None}]}

    def current_user_recently_played(self, limit):
        return {"items": [{"track": track(41)}]}

    def current_user_top_tracks(self, limit, time_range):
        return {"items": [track(51)]}

    def current_user_playlist_create(self, name, public):
        return playlist(99, name)

    def playlist_add_items(self, playlist_id, items):
        pass

    def current_user_saved_tracks_add(self, tracks):
        pass
