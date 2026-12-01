"""Registro das funções do sistema.

Cada função é escrita uma única vez e atende botões, comandos digitados e,
em seguida, o agente. Os parâmetros são descritos em JSON Schema, um formato
que não depende de nenhuma biblioteca de IA.
"""

from dataclasses import dataclass, field


class ActionError(Exception):
    """A função não pode ser executada; a mensagem explica o motivo."""


@dataclass(frozen=True)
class Parameter:
    """Um parâmetro inteiro. Outros tipos entram quando alguma função precisar."""

    description: str
    minimum: int
    maximum: int
    required: bool = False


@dataclass(frozen=True)
class Action:
    name: str
    description: str
    handler: object
    parameters: dict = field(default_factory=dict)

    def schema(self):
        properties = {
            name: {
                "type": "integer",
                "description": parameter.description,
                "minimum": parameter.minimum,
                "maximum": parameter.maximum,
            }
            for name, parameter in self.parameters.items()
        }
        required = [name for name, parameter in self.parameters.items() if parameter.required]
        return {"type": "object", "properties": properties, "required": required}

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
            # Alguns clientes entregam números inteiros como 25.0.
            if isinstance(value, float) and value.is_integer():
                value = int(value)
            if not isinstance(value, int) or isinstance(value, bool):
                raise ActionError(f"'{name}' precisa ser um número inteiro.")
            if not parameter.minimum <= value <= parameter.maximum:
                raise ActionError(f"'{name}' vai de {parameter.minimum} a {parameter.maximum}.")
            valid[name] = value
        return valid


@dataclass(frozen=True)
class Result:
    ok: bool
    message: str
    data: dict = field(default_factory=dict)


class Registry:
    def __init__(self):
        self._actions = {}

    def add(self, name, description, handler, parameters=None):
        if name in self._actions:
            raise ValueError(f"Função registrada duas vezes: {name}")
        self._actions[name] = Action(name, description, handler, parameters or {})

    def __contains__(self, name):
        return name in self._actions

    def __iter__(self):
        return iter(self._actions.values())

    def run(self, name, arguments=None):
        """Executa uma função. Erros esperados voltam no Result, sem exceção."""
        action = self._actions.get(name)
        if action is None:
            return Result(False, f"Função desconhecida: {name}.")
        try:
            outcome = action.handler(**action.validate(arguments or {}))
        except ActionError as error:
            return Result(False, str(error))
        message, data = outcome if isinstance(outcome, tuple) else (outcome, {})
        return Result(True, message, data)
