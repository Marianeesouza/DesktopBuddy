import unittest

from buddy.pomodoro import Event, Phase, Pomodoro, format_seconds


class FakeClock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


class PomodoroTest(unittest.TestCase):
    def setUp(self):
        self.clock = FakeClock()
        self.timer = Pomodoro(self.clock)

    def pass_minutes(self, minutes):
        self.clock.now += minutes * 60
        return self.timer.tick()

    def test_full_run_alternates_and_ends_without_trailing_break(self):
        self.timer.start(25, 5, 2)
        self.assertEqual(self.pass_minutes(25), Event.BREAK_STARTED)
        self.assertEqual(self.pass_minutes(5), Event.FOCUS_STARTED)
        self.assertEqual(self.timer.cycle, 2)
        self.assertEqual(self.pass_minutes(25), Event.FINISHED)
        self.assertIs(self.timer.phase, Phase.IDLE)

    def test_each_transition_is_reported_once(self):
        self.timer.start(25, 5, 4)
        self.assertEqual(self.pass_minutes(25), Event.BREAK_STARTED)
        self.assertIsNone(self.timer.tick())

    def test_zero_cycles_repeats(self):
        self.timer.start(1, 1, 0)
        for _ in range(20):
            self.assertEqual(self.pass_minutes(1), Event.BREAK_STARTED)
            self.assertEqual(self.pass_minutes(1), Event.FOCUS_STARTED)

    def test_without_break_goes_to_next_focus(self):
        self.timer.start(10, 0, 2)
        self.assertEqual(self.pass_minutes(10), Event.FOCUS_STARTED)
        self.assertEqual(self.pass_minutes(10), Event.FINISHED)

    def test_long_suspend_advances_only_one_phase(self):
        self.timer.start(25, 5, 4)
        self.assertEqual(self.pass_minutes(600), Event.BREAK_STARTED)
        self.assertIsNone(self.timer.tick())
        self.assertEqual(self.timer.display_seconds(), 300)

    def test_pause_freezes_time(self):
        self.timer.start(25, 5, 4)
        self.pass_minutes(10)
        self.timer.pause()
        self.assertIsNone(self.pass_minutes(60))
        self.assertEqual(self.timer.display_seconds(), 15 * 60)
        self.timer.resume()
        self.assertEqual(self.pass_minutes(15), Event.BREAK_STARTED)

    def test_extend_and_skip(self):
        self.timer.start(25, 5, 4)
        self.assertTrue(self.timer.extend(5))
        self.assertIsNone(self.pass_minutes(25))
        self.assertEqual(self.timer.display_seconds(), 300)
        self.assertEqual(self.timer.skip(), Event.BREAK_STARTED)

    def test_skip_while_paused_resumes(self):
        self.timer.start(25, 5, 4)
        self.timer.pause()
        self.timer.skip()
        self.assertTrue(self.timer.running)

    def test_free_focus_counts_up_and_never_ends(self):
        self.timer.start_free()
        self.assertIsNone(self.pass_minutes(90))
        self.assertEqual(self.timer.display_seconds(), 90 * 60)
        self.assertFalse(self.timer.extend(5))
        self.assertIsNone(self.timer.skip())

    def test_restart_replaces_previous_session(self):
        self.timer.start(25, 5, 4)
        self.timer.pause()
        self.timer.start_free()
        self.assertTrue(self.timer.running)
        self.assertFalse(self.timer.timed)

    def test_rejects_invalid_values(self):
        with self.assertRaises(ValueError):
            self.timer.start(0, 5, 4)
        with self.assertRaises(ValueError):
            self.timer.start(25, -1, 4)

    def test_format(self):
        self.assertEqual(format_seconds(65), "01:05")
        self.assertEqual(format_seconds(3661), "1:01:01")


if __name__ == "__main__":
    unittest.main()
