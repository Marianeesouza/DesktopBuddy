import unittest

from buddy.commands import Command, CommandError, parse


class ParseTest(unittest.TestCase):
    def test_focus_variants(self):
        self.assertEqual(parse("foco"), Command("start_free_focus"))
        self.assertEqual(parse("pomodoro"), Command("start_pomodoro"))
        self.assertEqual(parse("foco 50"), Command("start_pomodoro", {"focus_minutes": 50}))
        self.assertEqual(
            parse("FOCO 50 10 0"),
            Command("start_pomodoro", {"focus_minutes": 50, "break_minutes": 10, "cycles": 0}),
        )

    def test_simple_commands_ignore_case_accents_and_spaces(self):
        self.assertEqual(parse("  Pausár "), Command("pause_focus"))
        self.assertEqual(parse("continuar"), Command("resume_focus"))
        self.assertEqual(parse("+10"), Command("extend_phase", {"minutes": 10}))

    def test_unknown_text_returns_none(self):
        for text in ("", "   ", "toca uma música", "parar a música agora", "foco de 50 minutos", "pomodoro curto"):
            self.assertIsNone(parse(text), text)

    def test_invalid_values_explain_the_problem(self):
        for text in ("foco 0", "foco 25 -1", "foco 1 2 3 4", "+", "+0", "foco ²"):
            with self.assertRaises(CommandError, msg=text):
                parse(text)


if __name__ == "__main__":
    unittest.main()
