import json
import tempfile
import unittest
from pathlib import Path

from buddy.config import PROJECT_ROOT, Settings, load_config


class SettingsTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "nova" / "settings.json"

    def test_saved_changes_override_defaults(self):
        Settings({"focus_minutes": 30}, self.path).update(break_minutes=10, position=[-50, 20])
        loaded = Settings({"focus_minutes": 30}, self.path)
        self.assertEqual(loaded["focus_minutes"], 30)
        self.assertEqual(loaded["break_minutes"], 10)
        self.assertEqual(loaded["position"], [-50, 20])

    def test_invalid_values_are_ignored(self):
        self.path.parent.mkdir(parents=True)
        self.path.write_text(
            json.dumps({"focus_minutes": 0, "cycles": True, "sprite_size": 999, "position": "x"}),
            encoding="utf-8",
        )
        settings = Settings({}, self.path)
        self.assertEqual(
            (settings["focus_minutes"], settings["cycles"], settings["sprite_size"], settings["position"]),
            (25, 4, 192, None),
        )

    def test_corrupt_file_falls_back_to_defaults(self):
        self.path.parent.mkdir(parents=True)
        for content in ("{ quebrado", "[1, 2]"):
            self.path.write_text(content, encoding="utf-8")
            self.assertEqual(Settings({}, self.path)["focus_minutes"], 25)


class ProjectConfigTest(unittest.TestCase):
    def test_every_sprite_in_config_exists(self):
        for relative in load_config()["sprites"].values():
            self.assertTrue((PROJECT_ROOT / relative).is_file(), relative)


if __name__ == "__main__":
    unittest.main()
