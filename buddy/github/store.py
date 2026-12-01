"""Tarefas de um GitHub Project: busca, cópia local e alterações.

`snapshot` é imutável e trocado de uma vez, então a interface pode lê-lo sem
trava. A trava serve só para quem escreve (threads em segundo plano); a thread
da interface nunca deve chamar os métodos que a usam.
"""

import json
import os
import threading
import time
from dataclasses import asdict, dataclass, replace
from pathlib import Path

from buddy.github.client import GitHubError

STALE_SECONDS = 60
MAX_PAGES = 20
FILTERS = ("hoje", "backlog", "abertas", "concluidas")

QUERY = """
query($login: String!, $number: Int!, $cursor: String,
      $status: String!, $priority: String!, $date: String!) {
  user(login: $login) {
    projectV2(number: $number) {
      id
      title
      url
      fields(first: 50) {
        nodes {
          ... on ProjectV2Field { id name }
          ... on ProjectV2SingleSelectField { id name options { id name } }
        }
      }
      items(first: 100, after: $cursor) {
        pageInfo { hasNextPage endCursor }
        nodes {
          id
          type
          isArchived
          status: fieldValueByName(name: $status) {
            ... on ProjectV2ItemFieldSingleSelectValue { name }
          }
          priority: fieldValueByName(name: $priority) {
            ... on ProjectV2ItemFieldSingleSelectValue { name }
          }
          date: fieldValueByName(name: $date) {
            ... on ProjectV2ItemFieldDateValue { date }
          }
          content {
            ... on DraftIssue { title body }
            ... on Issue { title body number url repository { nameWithOwner } }
            ... on PullRequest { title body number url repository { nameWithOwner } }
          }
        }
      }
    }
  }
}
"""

SET_FIELD = """
mutation($project: ID!, $item: ID!, $field: ID!, $value: ProjectV2FieldValue!) {
  updateProjectV2ItemFieldValue(
    input: {projectId: $project, itemId: $item, fieldId: $field, value: $value}
  ) { projectV2Item { id } }
}
"""

CLEAR_FIELD = """
mutation($project: ID!, $item: ID!, $field: ID!) {
  clearProjectV2ItemFieldValue(input: {projectId: $project, itemId: $item, fieldId: $field}) {
    projectV2Item { id }
  }
}
"""

ADD_DRAFT = """
mutation($project: ID!, $title: String!, $body: String) {
  addProjectV2DraftIssue(input: {projectId: $project, title: $title, body: $body}) {
    projectItem { id }
  }
}
"""


@dataclass(frozen=True)
class Task:
    id: str
    title: str
    body: str = ""
    kind: str = "DRAFT_ISSUE"
    number: int | None = None
    url: str | None = None
    repository: str | None = None
    status: str | None = None
    priority: str | None = None
    date: str | None = None

    @property
    def reference(self):
        """Ex.: "repo#12", ou "rascunho"."""
        if not self.repository:
            return "rascunho"
        return f"{self.repository.split('/')[-1]}#{self.number}"


@dataclass(frozen=True)
class Snapshot:
    project_id: str
    title: str
    url: str
    fields: dict  # nome -> {"id": ..., "options": {nome: id}}
    tasks: tuple
    fetched_at: float
    from_cache: bool = False

    def find(self, task_id):
        return next((task for task in self.tasks if task.id == task_id), None)

    def options(self, field_name):
        return list(self.fields.get(field_name, {}).get("options", {}))


class ProjectStore:
    def __init__(self, config, graphql, cache_path, clock=time.time):
        """`config` é a seção "github" do config.json."""
        self.config = config
        self._graphql = graphql
        self._cache_path = Path(cache_path)
        self._clock = clock
        self._lock = threading.RLock()
        self.snapshot = self._load_cache()

    # Consultas, sem rede e sem trava

    def is_stale(self):
        snapshot = self.snapshot
        return (
            snapshot is None
            or snapshot.from_cache
            or self._clock() - snapshot.fetched_at > STALE_SECONDS
        )

    def select(self, filter_name="hoje", search=None):
        """Tarefas de um filtro, das mais urgentes para as menos."""
        snapshot = self.snapshot
        if snapshot is None:
            return []
        closed = set(self.config["closed_statuses"])
        wanted = {
            "hoje": lambda t: t.status in self.config["today_statuses"],
            "backlog": lambda t: t.status == self.config["new_item_status"],
            "abertas": lambda t: t.status not in closed,
            "concluidas": lambda t: t.status in closed,
        }[filter_name]
        needle = (search or "").casefold()
        priorities = snapshot.options(self.config["priority_field"])

        def urgency(task):
            return (
                task.status != self.config["in_progress_status"],
                priorities.index(task.priority) if task.priority in priorities else len(priorities),
                task.date or "9999-99-99",
                task.title.casefold(),
            )

        found = (t for t in snapshot.tasks if wanted(t) and needle in t.title.casefold())
        return sorted(found, key=urgency)

    def match_option(self, field_name, value):
        """Nome exato da opção de um campo, ignorando maiúsculas."""
        snapshot = self.snapshot
        options = snapshot.options(field_name) if snapshot else []
        return next((o for o in options if o.casefold() == value.casefold()), None)

    # Rede: chamar somente fora da thread da interface

    def refresh(self):
        with self._lock:
            variables = {
                "login": self.config["account"],
                "number": self.config["project_number"],
                "status": self.config["status_field"],
                "priority": self.config["priority_field"],
                "date": self.config["date_field"],
                "cursor": None,
            }
            tasks = []
            for _page in range(MAX_PAGES):
                user = self._graphql(QUERY, variables).get("user") or {}
                project = user.get("projectV2")
                if not project:
                    raise GitHubError("Projeto não encontrado. Confira \"github\" no config.json.")
                items = project["items"]
                tasks += filter(None, map(self._parse, items["nodes"]))
                if not items["pageInfo"]["hasNextPage"]:
                    break
                variables["cursor"] = items["pageInfo"]["endCursor"]
            fields = {
                node["name"]: {
                    "id": node["id"],
                    "options": {o["name"]: o["id"] for o in node.get("options", [])},
                }
                for node in project["fields"]["nodes"]
                if node.get("name")
            }
            self.snapshot = Snapshot(
                project["id"], project["title"], project["url"], fields, tuple(tasks), self._clock()
            )
            self._save_cache()
            return self.snapshot

    def set_field(self, task_id, field_name, value):
        """Altera um campo de uma tarefa. `value` None limpa o campo."""
        with self._lock:
            snapshot, task = self._require(task_id)
            field = snapshot.fields.get(field_name)
            if not field:
                raise GitHubError(f"O projeto não tem o campo \"{field_name}\".")
            variables = {"project": snapshot.project_id, "item": task_id, "field": field["id"]}
            if value is None:
                self._graphql(CLEAR_FIELD, variables)
            else:
                if field_name == self.config["date_field"]:
                    variables["value"] = {"date": value}
                elif value in field["options"]:
                    variables["value"] = {"singleSelectOptionId": field["options"][value]}
                else:
                    raise GitHubError(f"\"{value}\" não é uma opção de {field_name}.")
                self._graphql(SET_FIELD, variables)
            attribute = {
                self.config["status_field"]: "status",
                self.config["priority_field"]: "priority",
                self.config["date_field"]: "date",
            }[field_name]
            changed = replace(task, **{attribute: value})
            self._replace_tasks(tuple(changed if t.id == task_id else t for t in self.snapshot.tasks))
            return changed

    def create_draft(self, title, body=""):
        """Cria um rascunho. Retorna (tarefa, aviso ou None)."""
        with self._lock:
            if self.snapshot is None or self.snapshot.from_cache:
                self.refresh()  # garante os identificadores atuais antes de escrever
            data = self._graphql(
                ADD_DRAFT, {"project": self.snapshot.project_id, "title": title, "body": body}
            )
            task = Task(id=data["addProjectV2DraftIssue"]["projectItem"]["id"], title=title, body=body)
            self._replace_tasks(self.snapshot.tasks + (task,))
            status = self.config["new_item_status"]
            try:
                task = self.set_field(task.id, self.config["status_field"], status)
            except GitHubError as error:
                # O rascunho já existe: avisar evita que ele seja criado de novo.
                return task, f"Criada, mas sem o status {status}: {error}"
            return task, None

    # Internos

    def _require(self, task_id):
        snapshot = self.snapshot
        task = snapshot.find(task_id) if snapshot else None
        if task is None:
            raise GitHubError("Tarefa não encontrada. Atualize a lista.")
        return snapshot, task

    def _replace_tasks(self, tasks):
        self.snapshot = replace(self.snapshot, tasks=tasks)
        self._save_cache()

    @staticmethod
    def _parse(node):
        content = node.get("content") or {}
        if node.get("isArchived") or not content.get("title"):
            return None  # arquivado ou sem permissão de leitura
        return Task(
            id=node["id"],
            title=content["title"],
            body=content.get("body") or "",
            kind=node["type"],
            number=content.get("number"),
            url=content.get("url"),
            repository=(content.get("repository") or {}).get("nameWithOwner"),
            status=(node.get("status") or {}).get("name"),
            priority=(node.get("priority") or {}).get("name"),
            date=(node.get("date") or {}).get("date"),
        )

    def _cache_key(self):
        return f"{self.config['account']}/{self.config['project_number']}"

    def _load_cache(self):
        try:
            data = json.loads(self._cache_path.read_text(encoding="utf-8"))
            if data.pop("key") != self._cache_key():
                return None
            data["tasks"] = tuple(Task(**task) for task in data["tasks"])
            data["from_cache"] = True
            return Snapshot(**data)
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            return None

    def _save_cache(self):
        data = {**asdict(self.snapshot), "key": self._cache_key()}
        temporary = self._cache_path.with_suffix(".tmp")
        try:
            self._cache_path.parent.mkdir(parents=True, exist_ok=True)
            temporary.write_text(json.dumps(data), encoding="utf-8")
            os.replace(temporary, self._cache_path)
        except OSError as error:
            print(f"Não foi possível salvar a cópia das tarefas: {error}")
