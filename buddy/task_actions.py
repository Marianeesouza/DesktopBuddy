"""Funções de tarefas do GitHub Projects, para botões, comandos e agente.

Todas usam a rede e rodam em segundo plano. As que escrevem no GitHub pedem
confirmação quando quem chama é o agente.
"""

import datetime
from functools import wraps

from buddy.actions import ActionError, text
from buddy.github.client import GitHubError
from buddy.github.store import FILTERS

MAX_LISTED = 30
MAX_BODY = 2000
CLEAR = "limpar"


def _explained(handler):
    @wraps(handler)
    def wrapper(*args, **kwargs):
        try:
            return handler(*args, **kwargs)
        except GitHubError as error:
            raise ActionError(str(error)) from None

    return wrapper


def _summary(task):
    return {
        "task_id": task.id,
        "titulo": task.title,
        "referencia": task.reference,
        "status": task.status,
        "prioridade": task.priority,
        "data_alvo": task.date,
    }


def register(registry, store):
    config = store.config

    def known(task_id):
        task = store.snapshot.find(task_id) if store.snapshot else None
        if task is None:
            raise ActionError("Tarefa não encontrada. Use list_tasks para obter o task_id.")
        return task

    def refresh_if_stale():
        """Atualiza se preciso. Sem rede, segue com a cópia salva e avisa."""
        if not store.is_stale():
            return None
        try:
            store.refresh()
        except GitHubError as error:
            if store.snapshot is None:
                raise
            return f"Usando a cópia salva, que pode estar desatualizada. {error}"
        return None

    @_explained
    def refresh_tasks():
        store.refresh()
        return f"Tarefas atualizadas ({len(store.select('abertas'))} abertas)."

    @_explained
    def list_tasks(filtro="hoje", busca=None):
        warning = refresh_if_stale()
        found = store.select(filtro, busca)
        data = {
            "hoje": datetime.date.today().isoformat(),
            "total": len(found),
            "tarefas": [_summary(task) for task in found[:MAX_LISTED]],
        }
        if warning:
            data["aviso"] = warning
        return f"{len(found)} tarefa(s) em \"{filtro}\".", data

    @_explained
    def get_task(task_id):
        warning = refresh_if_stale()
        task = known(task_id)
        data = {**_summary(task), "descricao": task.body[:MAX_BODY]}
        if warning:
            data["aviso"] = warning
        return f"Li a tarefa \"{task.title}\".", data

    def change(task_id, changes):
        """Aplica (campo, valor) em ordem e diz o que ficou feito se falhar."""
        applied = []
        for field_name, value in changes:
            try:
                task = store.set_field(task_id, field_name, value)
            except GitHubError as error:
                done = f" Já alterado: {', '.join(applied)}." if applied else ""
                raise ActionError(f"{error}{done}") from None
            applied.append(field_name)
        return task

    def start_task(task_id):
        known(task_id)
        task = change(task_id, [(config["status_field"], config["in_progress_status"])])
        return f"\"{task.title}\" agora está em {task.status}.", _summary(task)

    def complete_task(task_id):
        known(task_id)
        task = change(task_id, [(config["status_field"], config["done_status"])])
        return f"\"{task.title}\" concluída.", _summary(task)

    def planned_changes(task_id, status, priority, target_date):
        """Valida tudo antes de escrever qualquer coisa."""
        known(task_id)
        changes = []
        for value, key in ((status, "status_field"), (priority, "priority_field")):
            if value is not None:
                option = store.match_option(config[key], value)
                if option is None:
                    options = ", ".join(store.snapshot.options(config[key])) or "nenhuma"
                    raise ActionError(f"\"{value}\" não existe em {config[key]}. Opções: {options}.")
                changes.append((config[key], option))
        if target_date is not None:
            if target_date.casefold() == CLEAR:
                changes.append((config["date_field"], None))
            else:
                try:
                    parsed = datetime.date.fromisoformat(target_date)
                except ValueError:
                    raise ActionError("Use a data no formato AAAA-MM-DD.") from None
                changes.append((config["date_field"], parsed.isoformat()))
        if not changes:
            raise ActionError("Informe o que mudar: status, prioridade ou data.")
        return changes

    def update_task(task_id, status=None, priority=None, target_date=None):
        task = change(task_id, planned_changes(task_id, status, priority, target_date))
        return f"\"{task.title}\" atualizada.", _summary(task)

    @_explained
    def create_task(title, description=""):
        task, warning = store.create_draft(title, description)
        return warning or f"Rascunho \"{title}\" criado em {task.status}.", _summary(task)

    # Textos de confirmação, montados a partir dos dados conhecidos

    def move_question(status_key):
        def question(task_id):
            return f"Mover \"{known(task_id).title}\" para {config[status_key]}?"

        return question

    def update_question(task_id, status=None, priority=None, target_date=None):
        changes = planned_changes(task_id, status, priority, target_date)
        listed = "; ".join(f"{name}: {value or 'sem valor'}" for name, value in changes)
        return f"Alterar \"{known(task_id).title}\" ({listed})?"

    def create_question(title, description=""):
        detail = f"\nDescrição: {description}" if description else ""
        return f"Criar o rascunho \"{title}\" no GitHub?{detail}"

    task_id = text("Identificador obtido de list_tasks. Nunca invente.", required=True)

    registry.add(
        "refresh_tasks", "Busca de novo as tarefas no GitHub.", refresh_tasks, background=True
    )
    registry.add(
        "list_tasks",
        "Lista tarefas do GitHub Projects, das mais urgentes para as menos (P0 é a maior prioridade).",
        list_tasks,
        {
            "filtro": text(
                "hoje: em andamento ou prontas (padrão). backlog. abertas: todas as não concluídas. concluidas.",
                choices=FILTERS,
            ),
            "busca": text("Trecho do título a procurar."),
        },
        background=True,
    )
    registry.add(
        "get_task", "Lê os detalhes e a descrição de uma tarefa.", get_task,
        {"task_id": task_id}, background=True,
    )
    registry.add(
        "start_task",
        "Marca a tarefa como em andamento no GitHub. Não inicia o cronômetro.",
        start_task, {"task_id": task_id},
        background=True, confirm=move_question("in_progress_status"),
    )
    registry.add(
        "complete_task", "Marca a tarefa como concluída.", complete_task,
        {"task_id": task_id}, background=True, confirm=move_question("done_status"),
    )
    registry.add(
        "update_task",
        "Muda status, prioridade ou data-alvo de uma tarefa.",
        update_task,
        {
            "task_id": task_id,
            "status": text("Nome de um status do projeto."),
            "priority": text("Nome de uma prioridade, como P0."),
            "target_date": text("Data AAAA-MM-DD, ou \"limpar\" para remover."),
        },
        background=True, confirm=update_question,
    )
    registry.add(
        "create_task",
        "Cria um rascunho de tarefa no projeto.",
        create_task,
        {
            "title": text("Título curto.", maximum=200, required=True),
            "description": text("Descrição opcional.", maximum=1000),
        },
        background=True, confirm=create_question,
    )
