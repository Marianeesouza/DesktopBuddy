"""Testa o agente com um modelo simulado, sem rede e sem chave."""

import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from google.genai import types

from buddy import focus_actions
from buddy.actions import Registry
from buddy.agent.gemini import GeminiModel, load_api_key
from buddy.agent.loop import Agent, AgentError, Cancelled
from buddy.agent.runner import AgentRunner
from buddy.pomodoro import Pomodoro

SETTINGS = {"focus_minutes": 25, "break_minutes": 5, "cycles": 4}


def reply(*parts):
    content = types.Content(role="model", parts=list(parts))
    return types.GenerateContentResponse(candidates=[types.Candidate(content=content)])


def text(value):
    return types.Part(text=value)


def call(name, call_id="1", signature=None, **arguments):
    return types.Part(
        function_call=types.FunctionCall(id=call_id, name=name, args=arguments),
        thought_signature=signature,
    )


class FakeModel:
    def __init__(self, *responses):
        self.responses = list(responses)
        self.requests = []

    def generate(self, contents):
        self.requests.append(list(contents))
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


def focus_registry():
    timer = Pomodoro(lambda: 0.0)
    registry = Registry()
    focus_actions.register(registry, timer, SETTINGS)
    return registry, timer


class AgentTest(unittest.TestCase):
    def setUp(self):
        self.registry, self.timer = focus_registry()

    def test_runs_functions_in_sequence_and_returns_signatures(self):
        first = reply(call("get_focus_status", "a", signature=b"assinatura-1"))
        second = reply(call("start_pomodoro", "b", signature=b"assinatura-2", focus_minutes=50))
        model = FakeModel(first, second, reply(text("Começou.")))

        self.assertEqual(Agent(model).run("começa", self.registry.run), "Começou.")
        self.assertEqual(self.timer.display_seconds(), 3000)

        last = model.requests[-1]
        self.assertEqual([c.role for c in last], ["user", "model", "user", "model", "user"])
        self.assertEqual(last[1].parts[0].thought_signature, b"assinatura-1")
        self.assertEqual(last[3].parts[0].thought_signature, b"assinatura-2")
        answer = last[4].parts[0].function_response
        self.assertEqual((answer.id, answer.name, answer.response["ok"]), ("b", "start_pomodoro", True))

    def test_parallel_calls_are_answered_together_in_order(self):
        model = FakeModel(reply(call("start_pomodoro", "a"), call("pause_focus", "b")), reply(text("ok")))
        Agent(model).run("começa pausado", self.registry.run)
        answers = model.requests[-1][-1].parts
        self.assertEqual([p.function_response.id for p in answers], ["a", "b"])
        self.assertTrue(self.timer.paused)

    def test_failures_go_back_to_the_model(self):
        model = FakeModel(reply(call("apagar_tudo")), reply(text("Não posso.")))
        Agent(model).run("apaga", self.registry.run)
        self.assertFalse(model.requests[-1][-1].parts[0].function_response.response["ok"])

    def test_stops_at_the_step_limit(self):
        model = FakeModel(*[reply(call("get_focus_status")) for _ in range(10)])
        with self.assertRaises(AgentError):
            Agent(model, max_steps=3).run("loop", self.registry.run)
        self.assertEqual(len(model.requests), 3)

    def test_thoughts_are_not_shown(self):
        model = FakeModel(reply(types.Part(text="pensando", thought=True), text("Oi.")))
        self.assertEqual(Agent(model).run("oi", self.registry.run), "Oi.")

    def test_empty_response_is_explained(self):
        for response in (types.GenerateContentResponse(candidates=[]), reply()):
            with self.assertRaises(AgentError):
                Agent(FakeModel(response)).run("oi", self.registry.run)

    def test_history_is_short_and_keeps_only_complete_turns(self):
        model = FakeModel(*[reply(text(str(i))) for i in range(3)], AgentError("sem rede"), reply(text("fim")))
        agent = Agent(model, history_turns=2)
        for message in ("um", "dois", "três"):
            agent.run(message, self.registry.run)
        with self.assertRaises(AgentError):
            agent.run("quatro", self.registry.run)
        agent.run("cinco", self.registry.run)
        asked = [c.parts[0].text for c in model.requests[-1] if c.role == "user"]
        self.assertEqual(asked, ["dois", "três", "cinco"])

    def test_idle_conversation_is_forgotten(self):
        now = [0.0]
        model = FakeModel(reply(text("a")), reply(text("b")))
        agent = Agent(model, idle_seconds=60, clock=lambda: now[0])
        agent.run("um", self.registry.run)
        now[0] = 61
        agent.run("dois", self.registry.run)
        self.assertEqual(len(model.requests[-1]), 1)

    def test_cancel_during_the_request_runs_nothing(self):
        cancelled = []

        class CancelWhileWaiting(FakeModel):
            def generate(self, contents):
                cancelled.append(True)
                return super().generate(contents)

        model = CancelWhileWaiting(reply(call("start_pomodoro")))
        with self.assertRaises(Cancelled):
            Agent(model).run("começa", self.registry.run, cancelled=lambda: bool(cancelled))
        self.assertFalse(self.timer.active)


class RunnerTest(unittest.TestCase):
    def setUp(self):
        self.registry, self.timer = focus_registry()
        self.done = []
        self.steps = []
        self.scheduled = []

    def runner(self, model, execute=None):
        return AgentRunner(
            Agent(model),
            execute=execute or (lambda name, args, respond: respond(self.registry.run(name, args))),
            schedule=lambda _ms, function: self.scheduled.append(function),
            on_action=self.steps.append,
            on_done=lambda message, failed: self.done.append((message, failed)),
        )

    def drive(self, runner, timeout=3):
        """Faz o papel do laço de eventos da interface."""
        end = time.time() + timeout
        while runner.busy and time.time() < end:
            if self.scheduled:
                self.scheduled.pop(0)()
            time.sleep(0.005)
        self.assertFalse(runner.busy, "o pedido não terminou")

    def test_functions_run_on_the_calling_thread(self):
        import threading

        threads = []

        def execute(name, arguments, respond):
            threads.append(threading.current_thread())
            respond(self.registry.run(name, arguments))

        runner = self.runner(FakeModel(reply(call("start_pomodoro")), reply(text("ok"))), execute)
        self.assertTrue(runner.submit("começa"))
        self.assertFalse(runner.submit("outro"))
        self.drive(runner)
        self.assertEqual(threads, [threading.main_thread()])
        self.assertEqual((self.done, len(self.steps)), ([("ok", False)], 1))

    def test_waits_for_a_late_answer(self):
        """Como numa confirmação: a função só responde quando o usuário decide."""
        pending = []
        runner = self.runner(
            FakeModel(reply(call("pause_focus")), reply(text("ok"))),
            lambda name, arguments, respond: pending.append(respond),
        )
        runner.submit("pausa")
        end = time.time() + 1
        while time.time() < end:
            if self.scheduled:
                self.scheduled.pop(0)()
            time.sleep(0.01)
        self.assertTrue(runner.busy)
        self.assertEqual((len(pending), self.done), (1, []))
        pending[0](self.registry.run("get_focus_status"))
        pending[0](self.registry.run("get_focus_status"))  # clique duplo
        self.drive(runner)
        self.assertEqual((len(self.steps), self.done), (1, [("ok", False)]))

    def test_late_answer_after_cancel_is_ignored(self):
        pending = []
        runner = self.runner(FakeModel(reply(call("pause_focus"))), lambda n, a, respond: pending.append(respond))
        runner.submit("pausa")
        end = time.time() + 3
        while not pending and time.time() < end:
            if self.scheduled:
                self.scheduled.pop(0)()
            time.sleep(0.01)
        runner.cancel()
        pending[0](self.registry.run("get_focus_status"))
        self.assertEqual((self.steps, self.done), ([], []))

    def test_cancel_blocks_pending_function(self):
        runner = self.runner(FakeModel(reply(call("start_pomodoro")), reply(text("ok"))))
        runner.submit("começa")
        time.sleep(0.2)  # a função já está na fila, esperando a interface
        job_poll = self.scheduled.pop(0)
        runner.cancel()
        job_poll()
        self.assertFalse(self.timer.active)
        self.assertEqual(self.done, [])

    def test_errors_reach_the_interface(self):
        runner = self.runner(FakeModel(AgentError("sem rede")))
        runner.submit("oi")
        self.drive(runner)
        self.assertEqual(self.done, [("sem rede", True)])

    def test_broken_function_does_not_hang(self):
        def execute(_name, _arguments, _respond):
            raise RuntimeError("quebrou")

        runner = self.runner(FakeModel(reply(call("pause_focus")), reply(text("falhou"))), execute)
        runner.submit("pausa")
        with mock.patch("traceback.print_exc"):
            self.drive(runner)
        self.assertFalse(self.steps[0].ok)


class GeminiTest(unittest.TestCase):
    def env(self, content):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = Path(folder.name) / ".env"
        path.write_text(content, encoding="utf-8")
        return path

    def test_key_is_read_from_env_file(self):
        path = self.env('#GEMINI_API_KEY=velha\nOUTRA=1\nexport GEMINI_API_KEY="nova" # nota\n')
        with mock.patch.dict("os.environ", clear=True):
            self.assertEqual(load_api_key(path), "nova")
            self.assertIsNone(load_api_key(self.env("GEMINI_API_KEY=\n")))
            self.assertIsNone(load_api_key(path.parent / "ausente"))
        with mock.patch.dict("os.environ", {"GEMINI_API_KEY": "do-ambiente"}):
            self.assertEqual(load_api_key(path), "do-ambiente")

    def test_every_registered_function_is_declared(self):
        registry, _timer = focus_registry()
        model = GeminiModel("chave-falsa", "modelo", registry)
        model._connect()
        declared = model._config.tools[0].function_declarations
        self.assertEqual([d.name for d in declared], [a.name for a in registry])
        self.assertTrue(model._config.automatic_function_calling.disable)

    def test_api_error_is_translated_without_leaking_the_key(self):
        from google.genai import errors

        registry, _timer = focus_registry()
        model = GeminiModel("chave-secreta", "modelo", registry)
        model._connect()
        failure = errors.APIError(429, {"error": {"message": "x", "status": "RESOURCE_EXHAUSTED"}})
        with mock.patch.object(model._client.models, "generate_content", side_effect=failure):
            with mock.patch("builtins.print") as printed, self.assertRaises(AgentError) as caught:
                model.generate([])
        self.assertIn("limite", str(caught.exception))
        self.assertNotIn("chave-secreta", str(caught.exception) + str(printed.call_args_list))


if __name__ == "__main__":
    unittest.main()
