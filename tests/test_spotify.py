import json
import socket
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qs, urlparse

from google.genai import types

from buddy import commands, spotify_actions
from buddy.actions import Registry
from buddy.agent.loop import Agent
from buddy.config import Settings, load_config
from buddy.spotify import SpotifyError
from buddy.spotify.auth import SCOPES, SpotifyAuth
from buddy.spotify.service import SpotifyService
from tests.fake_spotify import SECRET, FakeAuth, FakeSpotify


class Base(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.api = FakeSpotify()
        self.opened = []
        self.service = SpotifyService(
            FakeAuth(self.api), open_app=lambda: self.opened.append(True), sleep=lambda _s: None
        )
        self.settings = Settings(load_config(), self.folder / "settings.json")
        self.registry = Registry()
        spotify_actions.register(self.registry, self.service, self.settings)

    def run_ok(self, function, /, **arguments):
        result = self.registry.run(function, arguments)
        self.assertTrue(result.ok, f"{function}: {result.message}")
        return result

    def last(self, method):
        return next(c for c in reversed(self.api.calls) if c[0] == method)


# Um pedido válido para cada função; a ordem prepara as listas necessárias.
EVERY_CALL = [
    ("spotify_search", {"query": "rock"}),
    ("spotify_play_result", {"position": 1}),
    ("spotify_queue_result", {"position": 2}),
    ("spotify_save_result", {"position": 1}),
    ("spotify_show", {"lista": "minhas_playlists"}),
    ("spotify_add_current_to_playlist", {"playlist_name": "treino"}),
    ("spotify_set_focus_playlist", {"position": 1}),
    ("spotify_show_playlist_tracks", {"position": 1}),
    ("spotify_add_result_to_playlist", {"position": 1, "playlist_name": "foco"}),
    ("spotify_play_focus_playlist", {}),
    ("spotify_search_and_play", {"query": "jazz", "tipo": "playlist"}),
    ("spotify_play_my_playlist", {"name": "treino"}),
    ("spotify_show", {"lista": "tocando"}),
    ("spotify_save_current", {}),
    ("spotify_show", {"lista": "fila"}),
    ("spotify_show", {"lista": "recentes"}),
    ("spotify_show", {"lista": "mais_ouvidas"}),
    ("spotify_show", {"lista": "aparelhos"}),
    ("spotify_use_device", {"position": 1}),
    ("spotify_pause", {}),
    ("spotify_resume", {}),
    ("spotify_next", {}),
    ("spotify_previous", {}),
    ("spotify_set_volume", {"percent": 30}),
    ("spotify_set_shuffle", {"modo": "ligar"}),
    ("spotify_set_repeat", {"modo": "lista"}),
    ("spotify_create_playlist", {"name": "Nova"}),
]


class PrivacyTest(Base):
    """Nada vindo do Spotify pode chegar ao modelo."""

    def assert_clean(self, result, name):
        visible_to_model = json.dumps([result.message, result.data], ensure_ascii=False)
        self.assertNotIn(SECRET, visible_to_model, name)
        self.assertNotIn("spotify:", visible_to_model, name)

    def test_every_function_works_and_hides_spotify_content(self):
        self.assertEqual({name for name, _a in EVERY_CALL}, {a.name for a in self.registry})
        for name, arguments in EVERY_CALL:
            self.assert_clean(self.run_ok(name, **arguments), name)

    def test_errors_hide_spotify_content(self):
        for name, arguments in EVERY_CALL:  # prepara listas e estado
            self.registry.run(name, arguments)
        self.service.playlists = None
        for status in (401, 403, 404, 429, 500):
            self.api.fail = {m: status for m in dir(FakeSpotify) if not m.startswith("_") and m != "writes"}
            for name, arguments in EVERY_CALL:
                self.assert_clean(self.registry.run(name, arguments), name)

    def test_agent_conversation_carries_no_spotify_content(self):
        steps = [
            ("spotify_search_and_play", {"query": "rock"}),
            ("spotify_show", {"lista": "minhas_playlists"}),
            ("spotify_play_result", {"position": 2}),
        ]
        sent = []

        class Model:
            def generate(_self, contents):
                sent.append(list(contents))
                index = len(sent) - 1
                part = (
                    types.Part(function_call=types.FunctionCall(
                        id=str(index), name=steps[index][0], args=steps[index][1]))
                    if index < len(steps) else types.Part(text="Olhe o painel.")
                )
                return types.GenerateContentResponse(
                    candidates=[types.Candidate(content=types.Content(role="model", parts=[part]))])

        shown = []

        def execute(name, arguments):
            result = self.registry.run(name, arguments)
            shown.append(result.text)
            return result

        Agent(Model()).run("toca rock", execute)
        everything = "".join(c.model_dump_json() for c in sent[-1])
        self.assertNotIn(SECRET, everything)
        self.assertIn(SECRET, "".join(shown))  # o usuário continua vendo os nomes


class PlaybackTest(Base):
    def test_track_and_context_are_played_differently(self):
        self.run_ok("spotify_search_and_play", query="a")
        self.assertIn("uris", self.last("start_playback")[2])
        self.run_ok("spotify_search_and_play", query="a", tipo="album")
        self.assertIn("context_uri", self.last("start_playback")[2])

    def test_search_respects_the_page_limit(self):
        self.run_ok("spotify_search", query="a", pagina=3)
        self.assertEqual((self.last("search")[2]["limit"], self.last("search")[2]["offset"]), (10, 20))
        self.assertEqual(len(self.service.listing.items), 3)  # a entrada vazia foi ignorada

    def test_opens_spotify_when_there_is_no_device_and_gives_up(self):
        self.api.device_list = []
        result = self.registry.run("spotify_play_focus_playlist")
        self.assertFalse(result.ok)
        self.assertIn("aparelho", result.message)
        self.assertEqual(self.opened, [True])

    def test_idle_computer_is_used_when_nothing_is_active(self):
        self.api.device_list = [
            {"id": "tv", "name": "tv", "type": "TV", "is_active": False},
            {"id": "pc", "name": "pc", "type": "Computer", "is_active": False},
        ]
        self.run_ok("spotify_play_focus_playlist")
        self.assertEqual(self.last("start_playback")[2]["device_id"], "pc")

    def test_pause_and_resume_when_already_in_that_state(self):
        self.api.playing = False
        self.assertIn("não havia", self.run_ok("spotify_pause").message)
        self.api.playing = True
        self.assertIn("Já estava", self.run_ok("spotify_resume").message)
        self.assertNotIn("pause_playback", [c[0] for c in self.api.calls])

    def test_break_resumes_only_music_it_paused(self):
        self.assertTrue(self.service.pause_for_break())
        self.assertTrue(self.service.resume_after_break())
        self.api.playing = False
        self.assertFalse(self.service.pause_for_break())
        self.assertFalse(self.service.resume_after_break())
        self.assertFalse(self.api.playing)

    def test_manual_pause_during_break_is_respected(self):
        self.service.pause_for_break()
        self.run_ok("spotify_pause")
        self.assertFalse(self.service.resume_after_break())

    def test_wrong_positions_and_kinds_do_nothing(self):
        self.run_ok("spotify_show", lista="aparelhos")
        for name, position in (("spotify_play_result", 1), ("spotify_save_result", 1),
                               ("spotify_queue_result", 9)):
            self.assertFalse(self.registry.run(name, {"position": position}).ok, name)
        self.assertEqual(self.api.writes(), [])

    def test_playlist_names_ignore_accents_and_must_be_unique(self):
        self.run_ok("spotify_play_my_playlist", name="FÓCO profundo")
        result = self.registry.run("spotify_play_my_playlist", {"name": SECRET})
        self.assertIn("Mais de uma", result.message)
        self.assertEqual(self.service.listing.title, "Suas playlists")

    def test_cannot_add_to_someone_elses_playlist(self):
        self.run_ok("spotify_show", lista="minhas_playlists")
        self.run_ok("spotify_show", lista="tocando")
        result = self.registry.run("spotify_add_current_to_playlist", {"playlist_name": "outra pessoa"})
        self.assertFalse(result.ok)
        self.assertEqual(self.api.writes(), [])

    def test_playlist_tracks_accept_old_and_new_field_names(self):
        self.run_ok("spotify_show", lista="minhas_playlists")
        self.run_ok("spotify_show_playlist_tracks", position=1)
        self.assertEqual(len(self.service.listing.items), 2)

    def test_not_connected_is_explained(self):
        auth = SpotifyAuth(self.folder / ".env", self.folder / "token.json")
        service = SpotifyService(auth)
        with self.assertRaisesRegex(SpotifyError, "Conecte"):
            service.search("x")


class ConfirmationTest(Base):
    def test_only_account_changes_ask_for_confirmation(self):
        asking = {a.name for a in self.registry if a.confirm}
        self.assertEqual(asking, {
            "spotify_create_playlist", "spotify_save_result", "spotify_save_current",
            "spotify_add_result_to_playlist", "spotify_add_current_to_playlist",
        })

    def test_question_names_the_item_and_changes_with_the_list(self):
        self.run_ok("spotify_search", query="a")
        _problem, question = self.registry.confirmation("spotify_save_result", {"position": 1})
        self.assertIn(self.service.listing.items[0].name, question)
        self.run_ok("spotify_show", lista="fila")
        self.assertNotEqual(self.registry.confirmation("spotify_save_result", {"position": 1})[1], question)
        self.assertEqual(self.api.writes(), [])

    def test_saving_unknown_current_track_is_refused_without_network(self):
        problem, question = self.registry.confirmation("spotify_save_current", {})
        self.assertFalse(problem.ok)
        self.assertIsNone(question)
        self.assertEqual(self.api.calls, [])

    def test_all_functions_use_the_background(self):
        self.assertTrue(all(a.background for a in self.registry))

    def test_typed_music_commands_exist(self):
        for text in ("tocar", "silêncio", "próxima", "anterior"):
            self.assertIn(commands.parse(text).action, self.registry, text)


class SettingsTest(Base):
    def test_focus_playlist_is_validated(self):
        valid = self.settings["focus_playlist"]
        self.settings.update(focus_playlist="https://open.spotify.com/playlist/abc")
        self.assertEqual(self.settings["focus_playlist"], valid)
        self.settings.update(focus_playlist="")
        self.assertEqual(self.settings["focus_playlist"], "")


class LoginTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            self.port = probe.getsockname()[1]
        environment = {
            "SPOTIPY_CLIENT_ID": "id", "SPOTIPY_CLIENT_SECRET": "segredo",
            "SPOTIPY_REDIRECT_URI": f"http://127.0.0.1:{self.port}",
        }
        patcher = mock.patch.dict("os.environ", environment)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.auth = SpotifyAuth(self.folder / ".env", self.folder / "token.json")
        self.statuses = []

    def browser(self, make_query):
        """Faz o papel do Spotify redirecionando o navegador de volta."""

        def open_url(url):
            asked = parse_qs(urlparse(url).query)
            self.asked = asked

            def visit():
                for query in make_query(asked["state"][0]):
                    try:
                        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/?{query}", timeout=5) as r:
                            self.statuses.append(r.status)
                    except urllib.error.HTTPError as error:
                        self.statuses.append(error.code)

            threading.Thread(target=visit, daemon=True).start()

        return open_url

    def connect(self, make_query, **options):
        with mock.patch("spotipy.oauth2.SpotifyOAuth.get_access_token") as exchange:
            self.auth.connect(threading.Event(), self.browser(make_query), **options)
        return exchange

    def test_valid_return_exchanges_the_code_and_asks_every_scope(self):
        exchange = self.connect(lambda state: [f"code=abc&state={state}"])
        self.assertEqual(exchange.call_args.args[0], "abc")
        self.assertEqual(set(self.asked["scope"][0].split()), set(SCOPES))

    def test_forged_state_is_rejected(self):
        exchange = self.connect(lambda state: ["code=falso&state=errado", f"code=bom&state={state}"])
        self.assertEqual(self.statuses[0], 400)
        self.assertEqual(exchange.call_args.args[0], "bom")

    def test_denied_access_and_timeout(self):
        with self.assertRaisesRegex(SpotifyError, "não foi autorizado"):
            self.connect(lambda state: [f"error=access_denied&state={state}"])
        with self.assertRaisesRegex(SpotifyError, "demorou"):
            self.connect(lambda state: [], timeout=0.1)

    def test_cancel(self):
        cancelled = threading.Event()
        cancelled.set()
        with self.assertRaisesRegex(SpotifyError, "cancelado"):
            self.auth.connect(cancelled, lambda _url: None)

    def test_localhost_redirect_is_refused(self):
        with mock.patch.dict("os.environ", {"SPOTIPY_REDIRECT_URI": "http://localhost:8888"}):
            with self.assertRaisesRegex(SpotifyError, "127.0.0.1"):
                self.auth.connect(threading.Event(), lambda _url: self.fail("abriu o navegador"))

    def test_token_with_missing_scopes_does_not_count_as_connected(self):
        for scope, expected in (("user-read-playback-state", False), (" ".join(SCOPES), True)):
            self.auth.token_path.write_text(json.dumps({"access_token": "a", "scope": scope}), encoding="utf-8")
            self.assertEqual(self.auth.connected(), expected)


if __name__ == "__main__":
    unittest.main()
