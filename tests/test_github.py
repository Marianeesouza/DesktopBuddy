import io
import json
import tempfile
import threading
import time
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

from buddy import task_actions
from buddy.actions import Registry
from buddy.background import Background
from buddy.github.client import GitHubError, GraphQL, get_token
from buddy.github.store import ProjectStore
from tests.fake_github import CONFIG, FakeGitHub, item


class Base(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.cache = Path(folder.name) / "cache.json"
        self.now = [1000.0]
        self.github = FakeGitHub()
        self.store = self.make_store()
        self.registry = Registry()
        task_actions.register(self.registry, self.store)

    def make_store(self, config=CONFIG):
        return ProjectStore(config, self.github, self.cache, clock=lambda: self.now[0])


class StoreTest(Base):
    def titles(self, filter_name, search=None):
        return [task.title for task in self.store.select(filter_name, search)]

    def test_reads_all_pages_and_skips_archived_and_hidden_items(self):
        self.github.items += [item("x", "Arquivada", "Ready", isArchived=True),
                              {"id": "y", "type": "REDACTED", "content": None}]
        self.github.page_size = 3
        self.store.refresh()
        self.assertEqual(len(self.store.snapshot.tasks), 6)
        self.assertEqual(len(self.github.calls), 3)

    def test_filters_and_ordering(self):
        self.store.refresh()
        self.assertEqual(self.titles("hoje"), ["Escrever testes", "Corrigir login", "Revisar relatório"])
        self.assertEqual(self.titles("backlog"), ["Ideia solta"])
        self.assertEqual(len(self.titles("abertas")), 4)
        self.assertEqual(sorted(self.titles("concluidas")), ["Já feito", "Muito antigo"])
        self.assertEqual(self.titles("abertas", "LOGIN"), ["Corrigir login"])

    def test_reference(self):
        self.store.refresh()
        self.assertEqual(self.store.snapshot.find("b").reference, "app#12")
        self.assertEqual(self.store.snapshot.find("a").reference, "rascunho")

    def test_cache_survives_restart_and_is_stale(self):
        self.store.refresh()
        again = self.make_store()
        self.assertEqual(again.snapshot.tasks, self.store.snapshot.tasks)
        self.assertTrue(again.snapshot.from_cache and again.is_stale())

    def test_cache_of_another_project_or_broken_is_ignored(self):
        self.store.refresh()
        self.assertIsNone(self.make_store({**CONFIG, "project_number": 2}).snapshot)
        for content in ("{", "[]", '{"key": "conta-teste/1", "x": 1}'):
            self.cache.write_text(content, encoding="utf-8")
            self.assertIsNone(self.make_store().snapshot, content)

    def test_goes_stale_after_a_minute(self):
        self.store.refresh()
        self.assertFalse(self.store.is_stale())
        self.now[0] += 61
        self.assertTrue(self.store.is_stale())

    def test_set_field_sends_ids_and_updates_the_copy(self):
        self.store.refresh()
        self.store.set_field("a", "Status", "Done")
        _name, variables = self.github.calls[-1]
        self.assertEqual(variables, {"project": "PROJ", "item": "a", "field": "F-Status",
                                     "value": {"singleSelectOptionId": "O-Done"}})
        self.assertEqual(self.store.snapshot.find("a").status, "Done")
        self.assertEqual(self.make_store().snapshot.find("a").status, "Done")

    def test_date_can_be_set_and_cleared(self):
        self.store.refresh()
        self.store.set_field("a", "Target date", "2099-02-01")
        self.assertEqual(self.github.calls[-1][1]["value"], {"date": "2099-02-01"})
        self.store.set_field("a", "Target date", None)
        self.assertEqual(self.github.mutations[-1], "clear")
        self.assertIsNone(self.store.snapshot.find("a").date)

    def test_failed_write_leaves_the_copy_unchanged(self):
        self.store.refresh()
        self.github.fail["set"] = "sem rede"
        with self.assertRaises(GitHubError):
            self.store.set_field("a", "Status", "Done")
        self.assertEqual(self.store.snapshot.find("a").status, "Ready")

    def test_draft_goes_to_backlog(self):
        task, warning = self.store.create_draft("Nova", "texto")
        self.assertIsNone(warning)
        self.assertEqual((task.status, self.github.mutations), ("Backlog", ["add", "set"]))

    def test_draft_created_without_status_is_not_reported_as_failure(self):
        self.github.fail["set"] = "sem rede"
        task, warning = self.store.create_draft("Nova")
        self.assertIn("Criada, mas", warning)
        self.assertIsNotNone(self.store.snapshot.find(task.id))


class TaskActionsTest(Base):
    def test_listing_refreshes_and_returns_ids(self):
        result = self.registry.run("list_tasks")
        self.assertTrue(result.ok)
        self.assertEqual([t["task_id"] for t in result.data["tarefas"]], ["c", "b", "a"])
        self.assertIn("hoje", result.data)

    def test_offline_listing_uses_the_copy_with_a_warning(self):
        self.store.refresh()
        self.now[0] += 100
        self.github.fail["query"] = "sem rede"
        result = self.registry.run("list_tasks")
        self.assertTrue(result.ok)
        self.assertIn("cópia salva", result.data["aviso"])

    def test_offline_without_a_copy_fails(self):
        self.github.fail["query"] = "sem rede"
        self.assertEqual(self.registry.run("list_tasks").message, "sem rede")

    def test_unknown_task_writes_nothing(self):
        self.store.refresh()
        for name in ("start_task", "complete_task"):
            self.assertFalse(self.registry.run(name, {"task_id": "inventado"}).ok)
        self.assertEqual(self.github.mutations, [])

    def test_update_validates_everything_before_writing(self):
        self.store.refresh()
        for arguments in ({"status": "Done", "priority": "P9"},
                          {"priority": "P0", "target_date": "amanhã"},
                          {}):
            self.assertFalse(self.registry.run("update_task", {"task_id": "a", **arguments}).ok)
        self.assertEqual(self.github.mutations, [])

    def test_update_accepts_any_case_and_clears_date(self):
        self.store.refresh()
        arguments = {"task_id": "a", "status": "in PROGRESS", "priority": "p0", "target_date": "limpar"}
        self.assertTrue(self.registry.run("update_task", arguments).ok)
        task = self.store.snapshot.find("a")
        self.assertEqual((task.status, task.priority, task.date), ("In progress", "P0", None))

    def test_partial_failure_says_what_was_applied(self):
        self.store.refresh()
        self.github.fail["clear"] = "sem rede"
        result = self.registry.run(
            "update_task", {"task_id": "a", "priority": "P0", "target_date": "limpar"})
        self.assertFalse(result.ok)
        self.assertIn("Já alterado: Priority", result.message)

    def test_every_write_asks_for_confirmation_and_reads_do_not(self):
        self.store.refresh()
        writes = {
            "start_task": {"task_id": "a"},
            "complete_task": {"task_id": "a"},
            "update_task": {"task_id": "a", "priority": "P0"},
            "create_task": {"title": "Nova", "description": "corpo completo"},
        }
        for name, arguments in writes.items():
            problem, question = self.registry.confirmation(name, arguments)
            self.assertIsNone(problem, name)
            self.assertTrue(question, name)
        self.assertIn("Revisar relatório", self.registry.confirmation("complete_task", {"task_id": "a"})[1])
        self.assertIn("corpo completo", self.registry.confirmation("create_task", writes["create_task"])[1])
        for name, arguments in (("list_tasks", {}), ("get_task", {"task_id": "a"}), ("refresh_tasks", {})):
            self.assertEqual(self.registry.confirmation(name, arguments), (None, None), name)
        self.assertEqual(self.github.mutations, [])

    def test_all_network_functions_run_in_background(self):
        self.assertTrue(all(action.background for action in self.registry))

    def test_invalid_request_is_refused_before_asking(self):
        problem, question = self.registry.confirmation("complete_task", {"task_id": "x"})
        self.assertIsNone(question)
        self.assertFalse(problem.ok)

    def test_text_parameters_are_checked(self):
        self.assertFalse(self.registry.run("create_task", {"title": "   "}).ok)
        self.assertFalse(self.registry.run("create_task", {"title": "x" * 201}).ok)
        self.assertFalse(self.registry.run("list_tasks", {"filtro": "tudo"}).ok)
        self.assertEqual(self.github.mutations, [])


class ClientTest(unittest.TestCase):
    def graphql(self, payload=None, error=None):
        self.requests = []

        def opener(request, timeout):
            self.requests.append(request)
            if error:
                raise error
            return io.BytesIO(json.dumps(payload).encode())

        return GraphQL(lambda: "token-secreto", opener)

    def test_sends_the_token_and_returns_data(self):
        self.assertEqual(self.graphql({"data": {"ok": 1}})("query", {"a": 1}), {"ok": 1})
        self.assertEqual(self.requests[0].get_header("Authorization"), "Bearer token-secreto")

    def test_errors_are_explained_without_the_token_and_without_retry(self):
        cases = [
            ({"errors": [{"type": "INSUFFICIENT_SCOPES"}]}, None, "gh auth refresh"),
            ({"errors": [{"message": "campo ruim"}]}, None, "campo ruim"),
            (None, urllib.error.HTTPError("u", 401, "x", {}, None), "recusou"),
            (None, urllib.error.HTTPError("u", 502, "x", {}, None), "502"),
            (None, urllib.error.URLError("fora"), "internet"),
        ]
        for payload, error, expected in cases:
            with self.assertRaises(GitHubError) as caught:
                self.graphql(payload, error)("mutation")
            self.assertIn(expected, str(caught.exception))
            self.assertNotIn("token-secreto", str(caught.exception))
            self.assertEqual(len(self.requests), 1)

    def test_token_comes_from_the_chosen_gh_account(self):
        done = mock.Mock(returncode=0, stdout="abc\n")
        with mock.patch.dict("os.environ", clear=True), \
                mock.patch("subprocess.run", return_value=done) as run:
            self.assertEqual(get_token("conta", "inexistente"), "abc")
        self.assertEqual(run.call_args.args[0][-2:], ["--user", "conta"])

    def test_dedicated_token_has_priority(self):
        with mock.patch.dict("os.environ", {"DESKTOPBUDDY_GITHUB_TOKEN": "dedicado"}), \
                mock.patch("subprocess.run") as run:
            self.assertEqual(get_token("conta", "inexistente"), "dedicado")
        run.assert_not_called()

    def test_missing_or_logged_out_gh_is_explained(self):
        with mock.patch.dict("os.environ", clear=True):
            for patch in ({"side_effect": FileNotFoundError},
                          {"return_value": mock.Mock(returncode=1, stdout="")}):
                with mock.patch("subprocess.run", **patch), self.assertRaises(GitHubError):
                    get_token("conta", "inexistente")


class BackgroundTest(unittest.TestCase):
    def test_callbacks_run_on_the_calling_thread(self):
        scheduled, seen = [], []
        background = Background(lambda _ms, function: scheduled.append(function))
        background.run(lambda: 42, lambda v: seen.append((v, threading.current_thread())), seen.append)
        with mock.patch("traceback.print_exc"):
            background.run(lambda: 1 / 0, seen.append, lambda e: seen.append(type(e)))
            end = time.time() + 3
            while scheduled and time.time() < end:
                scheduled.pop(0)()
                time.sleep(0.005)
        self.assertIn((42, threading.main_thread()), seen)
        self.assertIn(ZeroDivisionError, seen)


if __name__ == "__main__":
    unittest.main()
