"""Comandos curtos digitados no painel, interpretados localmente."""

import unicodedata
from dataclasses import dataclass, field

MAX_WORK = 600
MAX_BREAK = 180
MAX_CYCLES = 99
MAX_EXTEND = 180

HELP = "foco · foco 25 5 4 · pomodoro · pausar · continuar · pular · +5 · parar · status · tarefas · tarefa: título · atualizar · musica · tocar · silêncio · próxima · anterior · limpar · config · sair"

_SIMPLE = {
    "pausar": "pause_focus",
    "pausa": "pause_focus",
    "continuar": "resume_focus",
    "retomar": "resume_focus",
    "parar": "stop_focus",
    "encerrar": "stop_focus",
    "pular": "skip_phase",
    "status": "get_focus_status",
    "config": "settings",
    "ajustes": "settings",
    "ajuda": "help",
    "limpar": "new_conversation",
    "tarefas": "show_tasks",
    "atualizar": "tasks_refresh",
    "musica": "show_music",
    "tocar": "spotify_resume",
    "silencio": "spotify_pause",
    "proxima": "spotify_next",
    "anterior": "spotify_previous",
    "?": "help",
    "sair": "quit",
}


class CommandError(ValueError):
    """O comando foi reconhecido, mas os valores não servem."""


@dataclass(frozen=True)
class Command:
    """`action` é o nome de uma função registrada ou uma ação da interface."""

    action: str
    args: dict = field(default_factory=dict)


def _normalize(text):
    decomposed = unicodedata.normalize("NFD", text.strip().lower())
    return "".join(c for c in decomposed if not unicodedata.combining(c))


def _number(text, label, minimum, maximum):
    if not (text.isascii() and text.isdigit()) or not minimum <= int(text) <= maximum:
        raise CommandError(f"{label}: use um número de {minimum} a {maximum}.")
    return int(text)


def parse(text):
    """Retorna um Command, ou None se o texto não for um comando conhecido."""
    # O título de uma tarefa mantém maiúsculas e acentos.
    prefix, separator, title = text.strip().partition(":")
    if separator and _normalize(prefix) == "tarefa":
        if not title.strip():
            raise CommandError("Escreva o título depois de \"tarefa:\".")
        return Command("task_create", {"title": title.strip()})

    words = _normalize(text).split()
    if not words:
        return None
    head, rest = words[0], words[1:]

    if head in _SIMPLE and not rest:
        return Command(_SIMPLE[head])

    if head.startswith("+") and not rest:
        return Command("extend_phase", {"minutes": _number(head[1:], "Minutos extras", 1, MAX_EXTEND)})

    if head == "pomodoro" and not rest:
        return Command("start_pomodoro")

    if head in ("foco", "focar", "pomodoro"):
        # Com palavras no meio é uma frase ("foco de 50 minutos"), não um comando.
        if any(c.isalpha() for word in rest for c in word):
            return None
        if not rest:
            return Command("start_free_focus")
        if len(rest) > 3:
            raise CommandError("Use: foco <minutos> [pausa] [ciclos].")
        limits = (
            ("focus_minutes", "Foco", 1, MAX_WORK),
            ("break_minutes", "Pausa", 0, MAX_BREAK),
            ("cycles", "Ciclos", 0, MAX_CYCLES),
        )
        # O que não for digitado usa o padrão dos ajustes.
        values = {
            key: _number(word, label, minimum, maximum)
            for word, (key, label, minimum, maximum) in zip(rest, limits)
        }
        return Command("start_pomodoro", values)

    return None
