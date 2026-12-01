"""Um GitHub Projects em memória, no formato das respostas GraphQL."""

from buddy.github import store
from buddy.github.client import GitHubError

CONFIG = {
    "account": "conta-teste",
    "project_number": 1,
    "status_field": "Status",
    "priority_field": "Priority",
    "date_field": "Target date",
    "today_statuses": ["In progress", "Ready"],
    "in_progress_status": "In progress",
    "done_status": "Done",
    "closed_statuses": ["Done", "Beyond Done"],
    "new_item_status": "Backlog",
}

STATUSES = ["Backlog", "Ready", "In progress", "Done", "Beyond Done"]


def item(item_id, title, status=None, priority=None, date=None, repo=None, number=None, **extra):
    content = {"title": title, "body": extra.pop("body", "")}
    if repo:
        content.update(number=number, repository={"nameWithOwner": repo},
                       url=f"https://github.com/{repo}/issues/{number}")
    return {
        "id": item_id,
        "type": "ISSUE" if repo else "DRAFT_ISSUE",
        "isArchived": False,
        "status": {"name": status} if status else None,
        "priority": {"name": priority} if priority else None,
        "date": {"date": date} if date else None,
        "content": content,
        **extra,
    }


def sample_items():
    return [
        item("a", "Revisar relatório", "Ready", "P1", "2099-01-10"),
        item("b", "Corrigir login", "Ready", "P0", repo="dono/app", number=12, body="Detalhes"),
        item("c", "Escrever testes", "In progress", "P2", repo="dono/app", number=14),
        item("d", "Ideia solta", "Backlog"),
        item("e", "Já feito", "Done"),
        item("f", "Muito antigo", "Beyond Done"),
    ]


class FakeGitHub:
    def __init__(self, items=None, page_size=100):
        self.items = sample_items() if items is None else items
        self.page_size = page_size
        self.calls = []
        self.fail = {}  # "query" ou nome da mutação -> mensagem

    @property
    def mutations(self):
        return [name for name, _variables in self.calls if name != "query"]

    def __call__(self, query, variables):
        names = {store.QUERY: "query", store.SET_FIELD: "set",
                 store.CLEAR_FIELD: "clear", store.ADD_DRAFT: "add"}
        name = names[query]
        self.calls.append((name, dict(variables)))
        if name in self.fail:
            raise GitHubError(self.fail[name])
        if name == "query":
            return {"user": {"projectV2": self._project(int(variables["cursor"] or 0))}}
        if name == "add":
            new_id = f"novo-{len(self.items)}"
            self.items.append(item(new_id, variables["title"], body=variables["body"]))
            return {"addProjectV2DraftIssue": {"projectItem": {"id": new_id}}}
        return {}

    def _project(self, start):
        def select(name, options):
            return {"id": f"F-{name}", "name": name,
                    "options": [{"id": f"O-{o}", "name": o} for o in options]}

        end = start + self.page_size
        return {
            "id": "PROJ",
            "title": "Projeto de teste",
            "url": "https://github.com/users/conta-teste/projects/1",
            "fields": {"nodes": [select("Status", STATUSES), select("Priority", ["P0", "P1", "P2"]),
                                 {"id": "F-date", "name": "Target date"}, {}]},
            "items": {
                "pageInfo": {"hasNextPage": end < len(self.items), "endCursor": str(end)},
                "nodes": self.items[start:end],
            },
        }
