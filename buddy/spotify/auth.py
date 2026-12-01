"""Login no Spotify, sem prompts de terminal e com tempo limite."""

import secrets
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from buddy.env import read_secret
from buddy.spotify import SpotifyError

SCOPES = (
    "user-read-playback-state",
    "user-modify-playback-state",
    "playlist-read-private",
    "playlist-modify-private",
    "playlist-modify-public",
    "user-library-modify",
    "user-read-recently-played",
    "user-top-read",
)
KEYS = ("SPOTIPY_CLIENT_ID", "SPOTIPY_CLIENT_SECRET", "SPOTIPY_REDIRECT_URI")
LOGIN_TIMEOUT = 180


class SpotifyAuth:
    def __init__(self, env_file, token_path):
        self._env_file = env_file
        self.token_path = Path(token_path)
        self._lock = threading.Lock()

    def configured(self):
        return all(read_secret(key, self._env_file) for key in KEYS)

    def connected(self):
        """Há um login salvo com todas as permissões? Não usa a rede."""
        if not self.token_path.is_file():
            return False
        token = self._oauth().cache_handler.get_cached_token()
        return bool(token) and set(SCOPES) <= set(str(token.get("scope", "")).split())

    def client(self):
        """Cliente com um token válido. Pode usar a rede para renová-lo."""
        if not self.connected():
            raise SpotifyError("Conecte o Spotify na aba Música.")
        import spotipy

        with self._lock:
            oauth = self._oauth()
            try:
                token = oauth.validate_token(oauth.cache_handler.get_cached_token())
            except Exception:
                raise SpotifyError("Não consegui renovar o login do Spotify. Conecte de novo.") from None
        if not token:
            raise SpotifyError("Conecte o Spotify na aba Música.")
        # Passar só o token impede o spotipy de abrir um login por conta própria.
        # Sem repetições automáticas: um 429 pode pedir esperas muito longas.
        return spotipy.Spotify(
            auth=token["access_token"], requests_timeout=10, retries=0, status_retries=0
        )

    def disconnect(self):
        self.token_path.unlink(missing_ok=True)

    def connect(self, cancelled, open_url=webbrowser.open, timeout=LOGIN_TIMEOUT):
        """Abre o navegador e espera o retorno. Bloqueia: rodar em segundo plano.

        Quem autoriza o acesso é o usuário, na página do Spotify.
        """
        if not self.configured():
            raise SpotifyError(f"Preencha no .env: {', '.join(KEYS)}.")
        redirect = urlparse(read_secret("SPOTIPY_REDIRECT_URI", self._env_file))
        if redirect.scheme != "http" or redirect.hostname != "127.0.0.1" or not redirect.port:
            raise SpotifyError("SPOTIPY_REDIRECT_URI precisa ser como http://127.0.0.1:3000")

        state = secrets.token_urlsafe(24)
        answer = {}

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                url = urlparse(self.path)
                query = parse_qs(url.query)
                valid = (url.path or "/") == (redirect.path or "/") and query.get("state") == [state]
                if valid:
                    answer.update({k: v[0] for k, v in query.items()})
                message = "Pode fechar esta aba e voltar ao Desktop Buddy." if valid else "Pedido inválido."
                self.send_response(200 if valid else 400)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.end_headers()
                self.wfile.write(message.encode())

            def log_message(self, *_args):
                pass  # a URL contém o código de autorização

        try:
            server = HTTPServer(("127.0.0.1", redirect.port), Handler)
        except OSError:
            raise SpotifyError(f"A porta {redirect.port} está ocupada. Feche o programa que a usa.") from None
        oauth = self._oauth()
        with server:
            server.timeout = 0.5
            open_url(oauth.get_authorize_url(state=state))
            end = time.monotonic() + timeout
            while not answer:
                if cancelled.is_set():
                    raise SpotifyError("Login cancelado.")
                if time.monotonic() > end:
                    raise SpotifyError("O login demorou demais. Tente de novo.")
                server.handle_request()
        if "code" not in answer:
            raise SpotifyError("O acesso não foi autorizado no Spotify.")
        try:
            oauth.get_access_token(answer["code"], as_dict=False, check_cache=False)
        except Exception:
            raise SpotifyError("O Spotify recusou o login. Confira as chaves no .env.") from None

    def _oauth(self):
        from spotipy.cache_handler import CacheFileHandler
        from spotipy.oauth2 import SpotifyOAuth

        self.token_path.parent.mkdir(parents=True, exist_ok=True)
        client_id, client_secret, redirect_uri = (read_secret(k, self._env_file) for k in KEYS)
        if not (client_id and client_secret and redirect_uri):
            raise SpotifyError(f"Preencha no .env: {', '.join(KEYS)}.")
        return SpotifyOAuth(
            client_id=client_id,
            client_secret=client_secret,
            redirect_uri=redirect_uri,
            scope=" ".join(SCOPES),
            open_browser=False,
            cache_handler=CacheFileHandler(cache_path=str(self.token_path)),
        )
