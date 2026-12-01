"""Chamadas GraphQL ao GitHub, autenticadas pelo GitHub CLI."""

import json
import subprocess
import urllib.error
import urllib.request

from buddy.env import read_secret

API_URL = "https://api.github.com/graphql"
TOKEN_NAME = "DESKTOPBUDDY_GITHUB_TOKEN"
TIMEOUT = 20


class GitHubError(Exception):
    """Falha que pode ser explicada ao usuário."""


def get_token(account, env_file):
    """Usa o token dedicado, se houver; senão, o do `gh` para a conta pedida.

    O token fica só na memória: não é salvo nem impresso.
    """
    dedicated = read_secret(TOKEN_NAME, env_file)
    if dedicated:
        return dedicated
    command = ["gh", "auth", "token", "--hostname", "github.com", "--user", account]
    try:
        done = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=TIMEOUT,
            # Com pythonw, evita que uma janela de terminal pisque.
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except FileNotFoundError:
        raise GitHubError("Instale o GitHub CLI (gh) para acessar o GitHub Projects.") from None
    except (OSError, subprocess.TimeoutExpired):
        raise GitHubError("Não consegui executar o GitHub CLI (gh).") from None
    token = done.stdout.strip()
    if done.returncode or not token:
        raise GitHubError(f"Entre na conta {account} com: gh auth login")
    return token


class GraphQL:
    def __init__(self, token_provider, opener=urllib.request.urlopen):
        self._token_provider = token_provider
        self._opener = opener
        self._token = None

    def __call__(self, query, variables=None):
        """Retorna `data`. Não repete pedidos, para não duplicar uma escrita."""
        if self._token is None:
            self._token = self._token_provider()
        request = urllib.request.Request(
            API_URL,
            data=json.dumps({"query": query, "variables": variables or {}}).encode(),
            headers={
                "Authorization": f"Bearer {self._token}",
                "Content-Type": "application/json",
                "User-Agent": "DesktopBuddy",
            },
        )
        try:
            with self._opener(request, timeout=TIMEOUT) as response:
                payload = json.load(response)
        except urllib.error.HTTPError as error:
            if error.code == 401:
                self._token = None  # o próximo pedido busca um token novo
                raise GitHubError("O GitHub recusou o login. Rode: gh auth status") from None
            raise GitHubError(f"O GitHub devolveu o erro {error.code}. Tente de novo.") from None
        except (OSError, ValueError):
            raise GitHubError("Não consegui falar com o GitHub. Verifique a internet.") from None

        errors = payload.get("errors")
        if errors:
            kinds = {error.get("type") for error in errors}
            if "INSUFFICIENT_SCOPES" in kinds:
                self._token = None
                raise GitHubError("Falta a permissão de Projects. Rode: gh auth refresh -s project")
            if "RATE_LIMITED" in kinds:
                raise GitHubError("Limite de uso do GitHub atingido. Tente mais tarde.")
            raise GitHubError(f"GitHub: {errors[0].get('message', 'erro desconhecido')}")
        return payload["data"]
