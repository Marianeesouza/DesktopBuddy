"""Spotify: login, reprodução, busca e biblioteca.

O spotipy só é importado no primeiro uso, para não atrasar a abertura do app.
"""


class SpotifyError(Exception):
    """Falha que pode ser explicada ao usuário.

    As mensagens podem chegar ao agente, então não levam nomes vindos do Spotify.
    """
