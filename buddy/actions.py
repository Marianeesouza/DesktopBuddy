"""Registro das funções do sistema.

Cada função é escrita uma única vez e atende botões, comandos digitados e o
agente. Os parâmetros são descritos em JSON Schema, um formato que não depende
de nenhuma biblioteca de IA.
"""

from dataclasses import dataclass, field


class ActionError(Exception):
    """A função não pode ser executada; a mensagem explica o motivo."""


@dataclass(frozen=True)
class Parameter:
    """Um número inteiro ou um texto.

    Para texto, `maximum` é o tamanho máximo e `choices` limita os valores.
    """

    description: str
    minimum: int | None = None
    maximum: int | None = None
    required: bool = False
    type: str = "integer"
    choices: tuple = ()

    def schema(self):
        result = {"type": self.type, "description": self.description}
        if self.type == "integer":
            result.update(minimum=self.minimum, maximum=self.maximum)
        elif self.choices:
            result["enum"] = list(self.choices)
        return result

    def check(self, name, value):
        if self.type == "string":
            if not isinstance(value, str) or not value.strip():
                raise ActionError(f"'{name}' precisa ser um texto.")
            value = value.strip()
            if self.maximum and len(value) > self.maximum:
                raise ActionError(f"'{name}' pode ter até {self.maximum} caracteres.")
            if self.choices and value not in self.choices:
                raise ActionError(f"'{name}' precisa ser: {', '.join(self.choices)}.")
            return value
        # Alguns clientes entregam números inteiros como 25.0.
        if isinstance(value, float) and value.is_integer():
            value = int(value)
        if not isinstance(value, int) or isinstance(value, bool):
            raise ActionError(f"'{name}' precisa ser um número inteiro.")
        if not self.minimum <= value <= self.maximum:
            raise ActionError(f"'{name}' vai de {self.minimum} a {self.maximum}.")
        return value


def text(description, maximum=200, required=False, choices=()):
    return Parameter(description, maximum=maximum, required=required, type="string", choices=choices)


@dataclass(frozen=True)
class Action:
    name: str
    description: str
    handler: object
    parameters: dict = field(default_factory=dict)
    background: bool = False  # usa a rede: rodar fora da thread da interface
    confirm: object = None  # descreve o efeito; o agente precisa de autorização

    def schema(self):
        return {
            "type": "object",
            "properties": {name: p.schema() for name, p in self.parameters.items()},
            "required": [name for name, p in self.parameters.items() if p.required],
        }

    def validate(self, arguments):
        unknown = sorted(set(arguments) - set(self.parameters))
        if unknown:
            raise ActionError(f"Parâmetros desconhecidos: {', '.join(unknown)}.")
        valid = {}
        for name, parameter in self.parameters.items():
            value = arguments.get(name)
            if value is None:
                if parameter.required:
                    raise ActionError(f"Falta o parâmetro '{name}'.")
                continue
            valid[name] = parameter.check(name, value)
        return valid


@dataclass(frozen=True)
class Result:
    """`message` e `data` podem ir para o agente; `display`, nunca."""

    ok: bool
    message: str
    data: dict = field(default_factory=dict)
    display: str = ""

    @property
    def text(self):
        """O que mostrar ao usuário."""
        return self.display or self.message


class Registry:
    def __init__(self):
        self._actions = {}

    def add(self, name, description, handler, parameters=None, background=False, confirm=None):
        if name in self._actions:
            raise ValueError(f"Função registrada duas vezes: {name}")
        self._actions[name] = Action(
            name, description, handler, parameters or {}, background, confirm
        )

    def __contains__(self, name):
        return name in self._actions

    def __iter__(self):
        return iter(self._actions.values())

    def get(self, name):
        return self._actions.get(name)

    def confirmation(self, name, arguments):
        """O que perguntar antes de o agente executar uma função.

        Retorna (erro, pergunta). Os dois são None quando não é preciso
        confirmar. A pergunta é montada pelo código, nunca pelo modelo.
        """
        action = self._actions.get(name)
        if action is None or action.confirm is None:
            return None, None
        try:
            return None, action.confirm(**action.validate(arguments or {}))
        except ActionError as error:
            return Result(False, str(error)), None

    def run(self, name, arguments=None):
        """Executa uma função. Erros esperados voltam no Result, sem exceção."""
        action = self._actions.get(name)
        if action is None:
            return Result(False, f"Função desconhecida: {name}.")
        try:
            outcome = action.handler(**action.validate(arguments or {}))
        except ActionError as error:
            return Result(False, str(error))
        return Result(True, *(outcome if isinstance(outcome, tuple) else (outcome,)))
