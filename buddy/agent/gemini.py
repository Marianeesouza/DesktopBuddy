"""Ligação com o Gemini pela biblioteca oficial google-genai."""

import os

from buddy.agent.loop import SYSTEM_PROMPT, AgentError

KEY_NAME = "GEMINI_API_KEY"
TIMEOUT_MS = 30_000


def load_api_key(env_file):
    """Procura a chave no ambiente e depois no arquivo .env. Nunca a imprime."""
    if os.environ.get(KEY_NAME):
        return os.environ[KEY_NAME].strip()
    key = None
    try:
        with open(env_file, encoding="utf-8-sig", errors="replace") as file:
            for line in file:
                name, separator, value = line.strip().partition("=")
                if separator and name.removeprefix("export ").strip() == KEY_NAME:
                    value = value.strip()
                    if value[:1] in ("'", '"'):
                        value = value[1:].split(value[0], 1)[0]
                    else:
                        value = value.split(" #", 1)[0].strip()
                    key = value or None  # a última definição vale
    except OSError:
        return None
    return key


def explain(code):
    if code in (400, 401, 403):
        return f"O Gemini recusou o pedido (erro {code}). Confira a chave GEMINI_API_KEY."
    if code == 404:
        return "Modelo do Gemini não encontrado. Confira \"agent.model\" no config.json."
    if code == 429:
        return "O limite de uso do Gemini foi atingido. Tente de novo mais tarde."
    if code >= 500:
        return "O Gemini está indisponível no momento. Tente de novo."
    return f"O Gemini devolveu o erro {code}."


class GeminiModel:
    def __init__(self, api_key, model, actions):
        """`actions` são as funções registradas que o agente poderá chamar."""
        self._api_key = api_key
        self.model = model
        self._actions = list(actions)
        self._client = None
        self._config = None

    def _connect(self):
        from google import genai
        from google.genai import types

        declarations = [
            types.FunctionDeclaration(
                name=action.name,
                description=action.description,
                parameters_json_schema=action.schema(),
            )
            for action in self._actions
        ]
        self._config = types.GenerateContentConfig(
            system_instruction=SYSTEM_PROMPT,
            tools=[types.Tool(function_declarations=declarations)],
            # As funções são executadas pelo nosso laço, na thread da interface.
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
        )
        self._client = genai.Client(
            api_key=self._api_key,
            http_options=types.HttpOptions(
                timeout=TIMEOUT_MS,
                # Repetir é seguro: nenhuma função roda antes de a resposta chegar.
                # O 429 fica de fora para não insistir contra o limite de uso.
                retry_options=types.HttpRetryOptions(attempts=3, http_status_codes=[500, 502, 503, 504]),
            ),
        )

    def generate(self, contents):
        try:
            from google.genai import errors

            if self._client is None:
                self._connect()
        except ImportError:
            raise AgentError("Instale as dependências: pip install -r requirements.txt") from None
        try:
            return self._client.models.generate_content(
                model=self.model, contents=contents, config=self._config
            )
        except errors.APIError as error:
            print(f"Erro do Gemini: {error.code} {error.status}")
            raise AgentError(explain(error.code)) from None
        except Exception as error:  # rede, tempo esgotado etc.
            print(f"Falha ao falar com o Gemini: {type(error).__name__}")
            raise AgentError("Não consegui falar com o Gemini. Verifique a internet.") from None
