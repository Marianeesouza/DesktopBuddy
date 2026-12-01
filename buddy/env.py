"""Lê um valor do ambiente ou do arquivo .env, sem alterar o ambiente."""

import os


def read_secret(name, env_file):
    """Retorna o valor ou None. Quem chama não deve imprimi-lo."""
    if os.environ.get(name):
        return os.environ[name].strip()
    found = None
    try:
        with open(env_file, encoding="utf-8-sig", errors="replace") as file:
            for line in file:
                key, separator, value = line.strip().partition("=")
                if separator and key.removeprefix("export ").strip() == name:
                    value = value.strip()
                    if value[:1] in ("'", '"'):
                        value = value[1:].split(value[0], 1)[0]
                    else:
                        value = value.split(" #", 1)[0].strip()
                    found = value or None  # a última definição vale
    except OSError:
        return None
    return found
