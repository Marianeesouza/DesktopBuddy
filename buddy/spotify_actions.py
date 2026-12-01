"""Funções do Spotify, para botões, comandos e agente.

A política do Spotify para desenvolvedores proíbe inserir conteúdo do Spotify
em modelos de IA. Por isso cada função separa:

- `message` e `data`: vão para o agente e são genéricos, sem nomes, listas ou
  estado vindos do Spotify;
- `display`: aparece só para o usuário.

O agente se refere aos itens pela posição na lista que o usuário vê.
"""

import re
import unicodedata
from functools import wraps

from buddy.actions import ActionError, Parameter, text
from buddy.spotify import SpotifyError
from buddy.spotify.service import REPEAT, SEARCH_TYPES, VIEWS

PLAYLIST_URI = re.compile(r"spotify:playlist:[A-Za-z0-9]{10,40}")
SHOWN = "A lista está na tela do usuário, numerada. Você não recebe o conteúdo dela."


def _normalize(value):
    decomposed = unicodedata.normalize("NFD", value.casefold())
    return "".join(c for c in decomposed if not unicodedata.combining(c)).strip()


def _label(item):
    return f"{item.name} — {item.detail}" if item.detail else item.name


def _explained(handler):
    @wraps(handler)
    def wrapper(*args, **kwargs):
        try:
            return handler(*args, **kwargs)
        except SpotifyError as error:
            raise ActionError(str(error)) from None

    return wrapper


def register(registry, spotify, settings):
    def item_at(position, kinds=None):
        items = spotify.listing.items
        if not 1 <= position <= len(items):
            raise ActionError("Não há item nessa posição na lista atual.")
        item = items[position - 1]
        if kinds and item.kind not in kinds:
            raise ActionError("O item dessa posição não serve para esta ação.")
        return item

    def current_track():
        playing = spotify.playing
        if not playing or not playing.item or playing.item.kind != "track":
            raise ActionError("Não sei qual música está tocando. Chame spotify_show com 'tocando'.")
        return playing.item

    def own_playlist(name):
        if spotify.playlists is None:
            raise ActionError("Chame spotify_show com 'minhas_playlists' antes.")
        wanted = _normalize(name)
        editable = [p for p in spotify.playlists if p.editable]
        matches = [p for p in editable if _normalize(p.name) == wanted] or [
            p for p in editable if wanted in _normalize(p.name)
        ]
        if len(matches) != 1:
            problem = "Nenhuma" if not matches else "Mais de uma"
            raise ActionError(f"{problem} playlist editável combina com esse nome.")
        return matches[0]

    def started(display):
        return "Reprodução iniciada. O usuário vê o que está tocando.", {}, display

    @_explained
    def search(query, tipo="musica", pagina=1):
        found = spotify.search(query, tipo, pagina)
        if not found:
            return "A busca não trouxe resultados.", {}, "Nenhum resultado."
        return SHOWN, {}, f"{len(found)} resultado(s) na aba Música."

    @_explained
    def search_and_play(query, tipo="musica"):
        found = spotify.search(query, tipo)
        if not found:
            raise ActionError("A busca não trouxe resultados.")
        spotify.play(found[0])
        return started(f"Tocando o 1º resultado: {_label(found[0])}")

    @_explained
    def show(lista):
        found = spotify.show(lista)
        count = f"{len(found)} item(ns)" if found else "Nada para mostrar"
        return SHOWN, {}, f"{spotify.listing.title}: {count} na aba Música."

    @_explained
    def playlist_tracks(position):
        spotify.show_playlist_tracks(item_at(position, ("playlist",)))
        return SHOWN, {}, "Faixas na aba Música."

    @_explained
    def play_result(position):
        item = item_at(position, ("track", "artist", "album", "playlist"))
        spotify.play(item)
        return started(f"Tocando: {_label(item)}")

    @_explained
    def queue_result(position):
        item = item_at(position, ("track",))
        spotify.add_to_queue(item)
        return "Adicionada à fila.", {}, f"Na fila: {_label(item)}"

    @_explained
    def play_my_playlist(name):
        if spotify.playlists is None:
            spotify.load_playlists()
        wanted = _normalize(name)
        matches = [p for p in spotify.playlists if _normalize(p.name) == wanted] or [
            p for p in spotify.playlists if wanted in _normalize(p.name)
        ]
        if not matches:
            raise ActionError("Nenhuma playlist do usuário combina com esse nome.")
        if len(matches) > 1:
            spotify.show("minhas_playlists")
            raise ActionError("Mais de uma playlist combina. Peça ao usuário a posição na lista.")
        spotify.play(matches[0])
        return started(f"Tocando a playlist {matches[0].name}")

    @_explained
    def play_focus_playlist():
        uri = settings["focus_playlist"]
        if not uri:
            raise ActionError("Nenhuma playlist de foco foi escolhida. Escolha uma na aba Música.")
        spotify.play_uri(context_uri=uri)
        return started("Tocando a playlist de foco.")

    @_explained
    def set_focus_playlist(position):
        item = item_at(position, ("playlist",))
        if not PLAYLIST_URI.fullmatch(item.uri):
            raise ActionError("Essa playlist não pode ser usada no foco.")
        settings.update(focus_playlist=item.uri)
        return "Playlist de foco definida.", {}, f"Playlist de foco: {item.name}"

    def simple(operation, message):
        @_explained
        def handler():
            operation()
            return message

        return handler

    @_explained
    def resume():
        return "Reprodução retomada." if spotify.resume() else "Já estava tocando."

    @_explained
    def pause():
        return "Música pausada." if spotify.pause() else "Já não havia nada tocando."

    @_explained
    def set_volume(percent):
        spotify.set_volume(percent)
        return f"Volume em {percent}%."

    @_explained
    def set_shuffle(modo):
        spotify.set_shuffle(modo == "ligar")
        return "Ordem aleatória ligada." if modo == "ligar" else "Ordem aleatória desligada."

    @_explained
    def set_repeat(modo):
        spotify.set_repeat(modo)
        return f"Repetição: {modo}."

    @_explained
    def use_device(position):
        device = item_at(position, ("device",))
        spotify.use_device(device)
        return "Aparelho trocado.", {}, f"Tocando em {device.name}."

    # Alterações na conta

    @_explained
    def create_playlist(name):
        spotify.create_playlist(name)
        return "Playlist privada criada."

    @_explained
    def save_result(position):
        track = item_at(position, ("track",))
        spotify.save_track(track)
        return "Música salva nos favoritos.", {}, f"Salva: {_label(track)}"

    @_explained
    def save_current():
        track = current_track()
        spotify.save_track(track)
        return "Música atual salva nos favoritos.", {}, f"Salva: {_label(track)}"

    @_explained
    def add_result_to_playlist(position, playlist_name):
        track, playlist = item_at(position, ("track",)), own_playlist(playlist_name)
        spotify.add_to_playlist(playlist, track)
        return "Música adicionada à playlist.", {}, f"{_label(track)} → {playlist.name}"

    @_explained
    def add_current_to_playlist(playlist_name):
        track, playlist = current_track(), own_playlist(playlist_name)
        spotify.add_to_playlist(playlist, track)
        return "Música atual adicionada à playlist.", {}, f"{_label(track)} → {playlist.name}"

    def ask_save(position):
        return f"Salvar \"{_label(item_at(position, ('track',)))}\" nos favoritos?"

    def ask_add(position, playlist_name):
        track = item_at(position, ("track",))
        return f"Adicionar \"{_label(track)}\" à playlist \"{own_playlist(playlist_name).name}\"?"

    position = Parameter("Número do item na lista que o usuário vê, começando em 1.", 1, 500, required=True)
    kind = text("O que procurar. Padrão: musica.", choices=tuple(SEARCH_TYPES))
    query = text("O que o usuário quer ouvir ou procurar.", maximum=200, required=True)
    playlist_name = text("Nome da playlist, como o usuário disse.", maximum=100, required=True)

    def add(name, description, handler, parameters=None, confirm=None):
        registry.add(name, description, handler, parameters, background=True, confirm=confirm)

    add("spotify_search_and_play", "Busca no Spotify e já toca o primeiro resultado.",
        search_and_play, {"query": query, "tipo": kind})
    add("spotify_search", "Busca no Spotify e mostra os resultados numerados ao usuário, sem tocar.",
        search, {"query": query, "tipo": kind,
                 "pagina": Parameter("Página de resultados, a partir de 1.", 1, 20)})
    add("spotify_show", "Mostra ao usuário uma lista do Spotify. Você não recebe o conteúdo.", show,
        {"lista": text("Qual lista mostrar.", required=True, choices=VIEWS)})
    add("spotify_show_playlist_tracks", "Mostra as faixas de uma playlist do usuário que está na lista.",
        playlist_tracks, {"position": position})
    add("spotify_play_result", "Toca o item de uma posição da lista na tela.", play_result,
        {"position": position})
    add("spotify_queue_result", "Põe na fila a música de uma posição da lista.", queue_result,
        {"position": position})
    add("spotify_play_my_playlist", "Toca uma playlist do usuário pelo nome.", play_my_playlist,
        {"name": playlist_name})
    add("spotify_play_focus_playlist", "Toca a playlist de foco escolhida pelo usuário.",
        play_focus_playlist)
    add("spotify_set_focus_playlist", "Define como playlist de foco a playlist de uma posição da lista.",
        set_focus_playlist, {"position": position})
    add("spotify_resume", "Retoma a música.", resume)
    add("spotify_pause", "Pausa a música (não pausa o cronômetro).", pause)
    add("spotify_next", "Vai para a próxima música.", simple(spotify.next, "Próxima música."))
    add("spotify_previous", "Volta para a música anterior.", simple(spotify.previous, "Música anterior."))
    add("spotify_set_volume", "Ajusta o volume do Spotify.", set_volume,
        {"percent": Parameter("Volume de 0 a 100.", 0, 100, required=True)})
    add("spotify_set_shuffle", "Liga ou desliga a ordem aleatória.", set_shuffle,
        {"modo": text("ligar ou desligar.", required=True, choices=("ligar", "desligar"))})
    add("spotify_set_repeat", "Ajusta a repetição.", set_repeat,
        {"modo": text("Modo de repetição.", required=True, choices=tuple(REPEAT))})
    add("spotify_use_device", "Passa a tocar no aparelho de uma posição da lista de aparelhos.",
        use_device, {"position": position})
    add("spotify_create_playlist", "Cria uma playlist privada.", create_playlist,
        {"name": playlist_name},
        confirm=lambda name: f"Criar a playlist privada \"{name}\"?")
    add("spotify_save_result", "Salva nos favoritos a música de uma posição da lista.", save_result,
        {"position": position}, confirm=ask_save)
    add("spotify_save_current", "Salva nos favoritos a música que está tocando.", save_current,
        confirm=lambda: f"Salvar \"{_label(current_track())}\" nos favoritos?")
    add("spotify_add_result_to_playlist", "Adiciona a música de uma posição a uma playlist do usuário.",
        add_result_to_playlist, {"position": position, "playlist_name": playlist_name}, confirm=ask_add)
    add("spotify_add_current_to_playlist", "Adiciona a música atual a uma playlist do usuário.",
        add_current_to_playlist, {"playlist_name": playlist_name},
        confirm=lambda playlist_name: (
            f"Adicionar \"{_label(current_track())}\" à playlist "
            f"\"{own_playlist(playlist_name).name}\"?"
        ))
