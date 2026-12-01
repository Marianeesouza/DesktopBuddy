import unittest

from buddy import commands, focus_actions
from buddy.actions import Registry
from buddy.pomodoro import Event, Phase, Pomodoro

SETTINGS = {"focus_minutes": 25, "break_minutes": 5, "cycles": 4}
INTERFACE_ACTIONS = {
    "settings", "help", "new_conversation", "show_tasks", "tasks_refresh", "show_music", "quit",
}


class FocusActionsTest(unittest.TestCase):
    def setUp(self):
        self.timer = Pomodoro(lambda: 0.0)
        self.events = []
        self.registry = Registry()
        focus_actions.register(self.registry, self.timer, SETTINGS, self.events.append)

    def test_start_uses_defaults_for_what_is_omitted(self):
        self.assertTrue(self.registry.run("start_pomodoro", {"focus_minutes": 50}).ok)
        self.assertEqual((self.timer.display_seconds(), self.timer.cycles), (3000, 4))

    def test_zero_is_not_replaced_by_the_default(self):
        self.registry.run("start_pomodoro", {"break_minutes": 0, "cycles": 0})
        self.assertEqual(self.timer.cycles, 0)
        self.registry.run("skip_phase")
        self.assertIs(self.timer.phase, Phase.FOCUS)

    def test_invalid_arguments_do_not_touch_the_timer(self):
        for arguments in (
            {"focus_minutes": 0},
            {"focus_minutes": "25"},
            {"focus_minutes": True},
            {"focus_minutes": 2.5},
            {"minutos": 25},
        ):
            self.assertFalse(self.registry.run("start_pomodoro", arguments).ok, arguments)
        self.assertFalse(self.timer.active)

    def test_whole_float_is_accepted(self):
        self.assertTrue(self.registry.run("start_pomodoro", {"focus_minutes": 30.0}).ok)

    def test_missing_required_and_unknown_function(self):
        self.registry.run("start_pomodoro")
        self.assertIn("minutes", self.registry.run("extend_phase").message)
        self.assertFalse(self.registry.run("formatar_disco").ok)

    def test_unavailable_actions_explain_why(self):
        for name in ("pause_focus", "resume_focus", "stop_focus", "skip_phase"):
            self.assertEqual(self.registry.run(name).message, "Nenhum foco em andamento.", name)
        self.registry.run("start_free_focus")
        self.assertIn("foco livre", self.registry.run("skip_phase").message)

    def test_skip_reports_the_new_phase(self):
        self.registry.run("start_pomodoro")
        self.registry.run("skip_phase")
        self.assertEqual(self.events, [Event.BREAK_STARTED])

    def test_status_returns_data(self):
        self.registry.run("start_pomodoro")
        data = self.registry.run("get_focus_status").data
        self.assertEqual((data["fase"], data["segundos_restantes"]), ("foco", 1500))

    def test_schema_lists_required_parameters(self):
        schemas = {action.name: action.schema() for action in self.registry}
        self.assertEqual(schemas["extend_phase"]["required"], ["minutes"])
        self.assertEqual(schemas["start_pomodoro"]["required"], [])

    def test_every_typed_command_reaches_a_real_function(self):
        for text in [*commands._SIMPLE, "foco", "foco 25 5 4", "pomodoro", "+5"]:
            command = commands.parse(text)
            if command.action.startswith("spotify_"):
                continue  # conferidos em test_spotify
            self.assertTrue(
                command.action in self.registry or command.action in INTERFACE_ACTIONS, text
            )


if __name__ == "__main__":
    unittest.main()
