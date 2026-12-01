"""Aba de música: controles, busca e listas do Spotify."""

import tkinter as tk

from buddy.ui import theme
from buddy.ui.scroll_list import ScrollList

LIST_HEIGHT = 210
# Criar componentes no Tk é lento (54 linhas levavam cerca de 1 s).
PAGE_ROWS = 15
MIN_LIST_HEIGHT = 90
# Altura aproximada do restante do painel, para a lista encolher em telas baixas.
OTHER_HEIGHT = 620
KINDS = (("musica", "Músicas"), ("artista", "Artistas"), ("album", "Álbuns"), ("playlist", "Playlists"))
SHORTCUTS = (
    (("minhas_playlists", "Minhas playlists"), ("fila", "Fila"), ("recentes", "Recentes")),
    (("mais_ouvidas", "Mais ouvidas"), ("aparelhos", "Aparelhos")),
)
REPEAT_CYCLE = {"off": ("lista", "Repetir: não"), "context": ("faixa", "Repetir: lista"),
                "track": ("desligado", "Repetir: faixa")}


class MusicView(tk.Frame):
    def __init__(self, parent, width, scale, actions, on_resize):
        super().__init__(parent, bg=theme.BACKGROUND)
        self.actions = actions
        self.on_resize = on_resize
        self.gap = round(6 * scale)
        self.wrap = width - round(34 * scale)
        self.kind = "musica"
        self._signature = None
        self._connected = None
        self._playing = None
        self._build_disconnected()
        self._build_connected(self._list_height(self.winfo_screenheight(), scale))

    @staticmethod
    def _list_height(screen_height, scale):
        available = screen_height - round(OTHER_HEIGHT * scale)
        return max(round(MIN_LIST_HEIGHT * scale), min(round(LIST_HEIGHT * scale), available))

    # Construção

    def _label(self, parent, **options):
        style = {"font": theme.FONT_SMALL, "fg": theme.MUTED, "wraplength": self.wrap,
                 "justify": "left", "anchor": "w"}
        style.update(options)
        return theme.label(parent, **style)

    def _bar(self, parent, buttons):
        bar = tk.Frame(parent, bg=theme.BACKGROUND)
        made = []
        for column, (label, command) in enumerate(buttons):
            button = theme.button(bar, label, command, font=theme.FONT_SMALL)
            button.grid(row=0, column=column, sticky="ew", padx=(0 if column == 0 else self.gap, 0))
            bar.columnconfigure(column, weight=1)
            made.append(button)
        bar.pack(fill="x", pady=(self.gap, 0))
        return made

    def _run(self, name, **arguments):
        return lambda: self.actions("music", name=name, arguments=arguments)

    def _build_disconnected(self):
        box = self.disconnected = tk.Frame(self, bg=theme.BACKGROUND)
        self.connect_text = self._label(box)
        self.connect_text.pack(fill="x")
        self.connect_button = theme.button(box, "Conectar ao Spotify", lambda: None, primary=True)
        self.connect_button.pack(fill="x", pady=(self.gap, 0), ipady=3)
        self._label(box, text="Sem conectar, as teclas de mídia do Windows ainda funcionam:").pack(
            fill="x", pady=(2 * self.gap, 0))
        self._bar(box, [(label, lambda k=key: self.actions("media_key", key=k)) for key, label in
                        (("previous", "Anterior"), ("play_pause", "Tocar/Pausar"), ("next", "Próxima"))])

    def _build_connected(self, height):
        box = self.connected_box = tk.Frame(self, bg=theme.BACKGROUND)
        self.now = self._label(box, fg=theme.TEXT, font=theme.FONT)
        self.now.pack(fill="x")
        _previous, self.toggle, _next = self._bar(box, [
            ("Anterior", self._run("spotify_previous")),
            ("Tocar", lambda: None),
            ("Próxima", self._run("spotify_next")),
        ])
        self.quieter, self.louder, self.shuffle, self.repeat = self._bar(
            box, [("Vol −", lambda: None), ("Vol +", lambda: None),
                  ("Aleatório", lambda: None), ("Repetir: não", lambda: None)])

        row = tk.Frame(box, bg=theme.BACKGROUND)
        row.pack(fill="x", pady=(2 * self.gap, 0))
        self.query = tk.StringVar()
        entry = tk.Entry(
            row, textvariable=self.query, font=theme.FONT, bg=theme.SURFACE, fg=theme.TEXT,
            insertbackground=theme.TEXT, relief="flat", highlightthickness=1,
            highlightbackground=theme.BORDER, highlightcolor=theme.ACCENT,
        )
        entry.bind("<Return>", lambda _event: self._search())
        theme.button(row, "Buscar", self._search, font=theme.FONT_SMALL).pack(
            side="right", padx=(self.gap, 0), ipadx=4)
        entry.pack(side="left", fill="x", expand=True, ipady=3)
        made = self._bar(box, [(label, lambda k=key: self._choose_kind(k)) for key, label in KINDS])
        self.kind_buttons = dict(zip((key for key, _label in KINDS), made))
        for line in SHORTCUTS:
            self._bar(box, [(label, self._run("spotify_show", lista=key)) for key, label in line])

        self.title = self._label(box)
        self.title.pack(fill="x", pady=(2 * self.gap, 0))
        self.list = ScrollList(box, height)
        self.list.pack(fill="x", pady=(2, 0))
        self.bottom = self._bar(box, [("▶ Playlist de foco", self._run("spotify_play_focus_playlist")),
                                      ("Desconectar", lambda: self.actions("spotify_disconnect"))])
        self._choose_kind("musica")

    # Exibição

    def render(self, connected, configured, connecting, playing, listing, busy, status):
        if connected != self._connected:
            self._connected = connected
            shown, hidden = self.connected_box, self.disconnected
            if not connected:
                shown, hidden = hidden, shown
            hidden.pack_forget()
            shown.pack(fill="x")
        if not connected:
            self._render_disconnected(configured, connecting, status)
        else:
            self._render_playing(playing, busy, status)
            self._render_list(listing)

    def _render_disconnected(self, configured, connecting, status):
        if not configured:
            text = "Para conectar, preencha SPOTIPY_CLIENT_ID, SPOTIPY_CLIENT_SECRET e SPOTIPY_REDIRECT_URI no .env."
        elif connecting:
            text = "Autorize o acesso na página do Spotify aberta no navegador."
        else:
            text = status or "Conecte para buscar, escolher o que tocar e ver a fila. Exige Premium."
        self.connect_text.config(text=text)
        self.connect_button.config(
            text="Cancelar" if connecting else "Conectar ao Spotify",
            state="normal" if configured else "disabled",
            command=lambda: self.actions("spotify_cancel" if connecting else "spotify_connect"),
        )

    def _render_playing(self, playing, busy, status):
        item = playing.item if playing else None
        text = f"{item.name} — {item.detail}" if item else "Nada tocando."
        if status:
            text = f"{text}\n{status}"
        if busy:
            text = f"{text}\nAguarde…"
        self.now.config(text=text)
        is_playing = bool(playing and playing.is_playing)
        self.toggle.config(text="Pausar" if is_playing else "Tocar",
                           command=self._run("spotify_pause" if is_playing else "spotify_resume"))
        volume = playing.volume if playing else None
        for button, step in ((self.quieter, -10), (self.louder, 10)):
            if volume is None:
                button.config(state="disabled")
            else:
                button.config(state="normal", command=self._run(
                    "spotify_set_volume", percent=max(0, min(100, volume + step))))
        shuffle = bool(playing and playing.shuffle)
        self.shuffle.config(fg=theme.ACCENT if shuffle else theme.TEXT, command=self._run(
            "spotify_set_shuffle", modo="desligar" if shuffle else "ligar"))
        following, label = REPEAT_CYCLE.get(playing.repeat if playing else "off", REPEAT_CYCLE["off"])
        self.repeat.config(text=label, command=self._run("spotify_set_repeat", modo=following))

    def _render_list(self, listing):
        if listing == self._signature:
            return
        self._signature = listing
        self.list.clear()
        self.title.config(text=f"{listing.title} · dados do Spotify" if listing.title else
                          "Busque ou escolha uma lista.")
        if listing.title and not listing.items:
            self._label(self.list.rows, text="Nada aqui.").pack(fill="x")
        self.list.to_top()
        self._append_rows(listing.items, 0)

    def _append_rows(self, items, start):
        """Acrescenta a próxima leva, mantendo a numeração e a rolagem."""
        end = min(start + PAGE_ROWS, len(items))
        for position in range(start + 1, end + 1):
            self._row(position, items[position - 1])
        if end < len(items):
            def show_more():
                more.destroy()
                self._append_rows(items, end)

            more = theme.button(
                self.list.rows, f"Mostrar mais ({len(items) - end})", show_more, font=theme.FONT_SMALL
            )
            more.pack(fill="x")
        self.list.fit()
        self.on_resize()

    def _row(self, position, item):
        row = tk.Frame(self.list.rows, bg=theme.SURFACE)
        row.pack(fill="x", pady=(0, self.gap))
        style = {"bg": theme.SURFACE, "wraplength": self.wrap - 16}
        self._label(row, text=f"{position}. {item.name}", fg=theme.TEXT, **style).pack(
            fill="x", padx=8, pady=(3, 0))
        if item.detail:
            self._label(row, text=item.detail, **style).pack(fill="x", padx=8)
        bar = tk.Frame(row, bg=theme.SURFACE)
        bar.pack(fill="x", padx=4, pady=(1, 4))
        buttons = []
        if item.kind == "device":
            buttons.append(("Usar", "spotify_use_device"))
        else:
            buttons.append(("▶ Tocar", "spotify_play_result"))
        if item.kind == "track":
            buttons += [("+ Fila", "spotify_queue_result"), ("♥ Salvar", "spotify_save_result")]
        if item.kind == "playlist":
            if item.editable:
                buttons.append(("Faixas", "spotify_show_playlist_tracks"))
            buttons.append(("Usar no foco", "spotify_set_focus_playlist"))
        small = {"font": theme.FONT_SMALL, "bg": theme.SURFACE_HOVER, "highlightbackground": theme.SURFACE}
        for label, name in buttons:
            theme.button(bar, label, self._run(name, position=position), **small).pack(
                side="left", padx=(0, 4), ipadx=2)
        if item.url:
            theme.button(bar, "Abrir", lambda u=item.url: self.actions("music_open", url=u), **small).pack(
                side="right")

    # Eventos

    def _choose_kind(self, key):
        self.kind = key
        for name, button in self.kind_buttons.items():
            button.config(fg=theme.ACCENT if name == key else theme.MUTED)

    def _search(self):
        query = self.query.get().strip()
        if query:
            self._run("spotify_search", query=query[:200], tipo=self.kind)()
