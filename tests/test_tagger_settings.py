"""The per-user folder and settings.toml (Auto-Tag and tag suggestions)."""

import tempfile
import unittest
from pathlib import Path

from tagger import paths, settings
from tagger.registry import ALLOWED_SUFFIXES, MODELS


class PathsTest(unittest.TestCase):
    HOME = Path("/home/someone")

    def test_windows(self):
        d = paths.data_dir({"LOCALAPPDATA": r"C:\Users\x\AppData\Local"}, "win32", self.HOME)
        self.assertEqual(d, Path(r"C:\Users\x\AppData\Local") / "MultiBooruUploader")

    def test_windows_without_localappdata(self):
        d = paths.data_dir({}, "win32", self.HOME)
        self.assertEqual(d, self.HOME / "AppData" / "Local" / "MultiBooruUploader")

    def test_macos(self):
        d = paths.data_dir({}, "darwin", self.HOME)
        self.assertEqual(d, self.HOME / "Library" / "Application Support" / "MultiBooruUploader")

    def test_linux_default_and_xdg(self):
        self.assertEqual(paths.data_dir({}, "linux", self.HOME),
                         self.HOME / ".local" / "share" / "MultiBooruUploader")
        self.assertEqual(paths.data_dir({"XDG_DATA_HOME": "/data"}, "linux", self.HOME),
                         Path("/data") / "MultiBooruUploader")
        # The XDG spec: a relative value is ignored.
        self.assertEqual(paths.data_dir({"XDG_DATA_HOME": "rel"}, "linux", self.HOME),
                         self.HOME / ".local" / "share" / "MultiBooruUploader")

    def test_models_dir(self):
        root = Path("/x/MultiBooruUploader")
        self.assertEqual(paths.models_dir(None, root), root / "models")
        self.assertEqual(paths.models_dir("/elsewhere/models", root), Path("/elsewhere/models"))
        self.assertEqual(paths.settings_path(root), root / "settings.toml")


class SettingsTest(unittest.TestCase):
    def test_defaults(self):
        s = settings.parse("")
        self.assertEqual(s, settings.Settings())
        self.assertEqual(s.furry_threshold, "balanced")
        self.assertEqual(s.anime_general_threshold, 0.35)
        self.assertEqual(s.anime_character_threshold, 0.85)
        self.assertEqual(s.max_new_tags, 200)
        self.assertEqual(s.unload_after_minutes, 10)
        self.assertEqual(settings.parse("[auto_tag]\n"), settings.Settings())

    def test_missing_file_means_defaults(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(settings.load(Path(d) / "settings.toml"), settings.Settings())

    def test_all_settings(self):
        s = settings.parse(
            '[auto_tag]\nfurry_threshold = 0.4\nanime_general_threshold = 0.5\n'
            'anime_character_threshold = 0.9\nmax_new_tags = 20\n'
            'exclude_tags = ["Simple Background", "simple_background", "white_background"]\n'
            'unload_after_minutes = 1\nmodels_folder = " D:/models "\n')
        self.assertEqual(s.furry_threshold, 0.4)
        self.assertEqual(s.anime_general_threshold, 0.5)
        self.assertEqual(s.max_new_tags, 20)
        self.assertEqual(s.exclude_tags, ("simple_background", "white_background"))
        self.assertEqual(s.unload_after_minutes, 1)
        self.assertEqual(s.models_folder, "D:/models")

    def test_utf8_bom_file(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "settings.toml"
            p.write_bytes(b"\xef\xbb\xbf[auto_tag]\nmax_new_tags = 5\n")
            self.assertEqual(settings.load(p).max_new_tags, 5)

    def assertStops(self, text, *words):
        with self.assertRaises(settings.SettingsError) as cm:
            settings.parse(text)
        message = str(cm.exception)
        self.assertTrue(message.startswith("settings.toml"), message)
        self.assertIn("start the app again", message)
        self.assertNotIn("\n", message)
        for w in words:
            self.assertIn(w, message)

    def test_mistakes_stop_with_one_line(self):
        self.assertStops("[auto_tag]\nanime_general_threshold = 2\n",
                         "anime_general_threshold", "0.05 to 0.95", "(it is 2)")
        self.assertStops("[auto_tag]\nanime_general_threshold = true\n", "anime_general_threshold")
        self.assertStops("[auto_tag]\nmax_new_tags = 0\n", "max_new_tags", "1 to 300")
        self.assertStops("[auto_tag]\nmax_new_tags = 5.5\n", "whole number")
        self.assertStops('[auto_tag]\nfurry_threshold = "calibrated"\n', "furry_threshold",
                         '"balanced", "careful", "moderate" or "strict"', "0.05 to 0.95")
        self.assertStops("[auto_tag]\nfurry_threshold = 1.5\n", "furry_threshold")
        self.assertStops('[auto_tag]\nexclude_tags = "solo"\n', "exclude_tags")
        self.assertStops('[auto_tag]\nexclude_tags = [1]\n', "exclude_tags")
        self.assertStops('[auto_tag]\nmodels_folder = ""\n', "models_folder")
        self.assertStops("[auto_tag]\nunload_after_minutes = 0\n", "unload_after_minutes")

    def test_unknown_and_invalid(self):
        self.assertStops("[auto_tag]\nanime_model = \"pixai\"\n", "unknown setting",
                         "anime_model")
        self.assertStops("[other]\nx = 1\n", "unknown section")
        self.assertStops("max_new_tags = 5\n", "unknown section")
        self.assertStops("auto_tag = 5\n", "must be a section")
        self.assertStops("[auto_tag\n", "isn't valid TOML", "line")

    def test_message_never_has_a_path(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "settings.toml"
            p.write_text("[auto_tag]\nmax_new_tags = -1\n", encoding="utf-8")
            with self.assertRaises(settings.SettingsError) as cm:
                settings.load(p)
            self.assertNotIn(d, str(cm.exception))
            p.write_bytes(b"\xff\xfe[")
            with self.assertRaises(settings.SettingsError) as cm:
                settings.load(p)
            self.assertIn("UTF-8", str(cm.exception))

    def test_readme_example_is_valid_and_shows_the_defaults(self):
        readme = (Path(__file__).resolve().parent.parent / "README.md").read_text(encoding="utf-8")
        start = readme.index("```toml\n[auto_tag]")
        example = readme[start + len("```toml\n"):readme.index("```", start + 7)]
        self.assertEqual(settings.parse(example), settings.Settings())
        # The same lines as the file the app writes.
        self.assertTrue(settings.TEMPLATE.endswith(example), example)

    def test_furry_presets(self):
        for name in settings.FURRY_PRESETS:
            self.assertEqual(settings.parse(f'[auto_tag]\nfurry_threshold = "{name}"\n')
                             .furry_threshold, name)
        # One word to change: capitals and spaces around it don't matter.
        self.assertEqual(settings.parse('[auto_tag]\nfurry_threshold = " Careful "\n')
                         .furry_threshold, "careful")

    def test_suggestions_switch(self):
        self.assertTrue(settings.Settings().suggestions_enabled)
        self.assertFalse(settings.parse("[suggestions]\nenabled = false\n").suggestions_enabled)
        both = settings.parse("[auto_tag]\nmax_new_tags = 5\n[suggestions]\nenabled = false\n")
        self.assertEqual((both.max_new_tags, both.suggestions_enabled), (5, False))
        self.assertStops('[suggestions]\nenabled = "false"\n', "enabled", "true or false")
        self.assertStops("[suggestions]\nenabled = 0\n", "enabled", "true or false")
        self.assertStops("[suggestions]\nmax = 3\n", "unknown setting", "[suggestions]")
        self.assertEqual(settings.Settings().suggestions_shown, 10)
        self.assertEqual(settings.parse("[suggestions]\nmax_shown = 20\n").suggestions_shown, 20)
        self.assertStops("[suggestions]\nmax_shown = 0\n", "max_shown", "1 to 20")
        self.assertStops("[suggestions]\nmax_shown = 21\n", "max_shown", "1 to 20")
        self.assertStops("[suggestions]\nmax_shown = 5.5\n", "max_shown", "whole number")
        self.assertTrue(settings.Settings().suggestions_colors)
        self.assertFalse(settings.parse("[suggestions]\ncolors = false\n").suggestions_colors)
        self.assertStops('[suggestions]\ncolors = "no"\n', "colors", "true or false")
        self.assertStops("[suggestions]\nmax_new_tags = 3\n", "unknown setting")

    def test_highlight_switch(self):
        self.assertTrue(settings.Settings().highlight_tags)
        self.assertFalse(settings.parse("[tag_boxes]\nhighlight = false\n").highlight_tags)
        self.assertStops('[tag_boxes]\nhighlight = "off"\n', "highlight", "true or false")
        self.assertStops("[tag_boxes]\ncolors = false\n", "unknown setting", "[tag_boxes]")

    def test_template_is_written_once_and_holds_the_defaults(self):
        self.assertEqual(settings.parse(settings.TEMPLATE), settings.Settings())
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "new folder" / "settings.toml"
            self.assertTrue(settings.ensure_file(p))
            self.assertEqual(settings.load(p), settings.Settings())
            p.write_text("[suggestions]\nenabled = false\n", encoding="utf-8")
            self.assertFalse(settings.ensure_file(p))  # never replaces an edited file
            self.assertFalse(settings.load(p).suggestions_enabled)

    def test_template_that_cannot_be_written_is_skipped(self):
        with tempfile.TemporaryDirectory() as d:
            blocker = Path(d) / "file"
            blocker.write_text("x", encoding="utf-8")
            with self.assertLogs("mbu.settings", "WARNING") as logs:
                self.assertFalse(settings.ensure_file(blocker / "settings.toml"))
            self.assertIn("defaults apply", logs.output[0])
            self.assertNotIn(d, logs.output[0])


class RegistryTest(unittest.TestCase):
    def test_entries_are_pinned_and_complete(self):
        self.assertEqual(set(MODELS), {"furry", "anime"})
        for kind, m in MODELS.items():
            self.assertEqual(m.kind, kind)
            self.assertRegex(m.revision, r"^[0-9a-f]{40}$")
            self.assertIn(m.license, ("Apache-2.0", "MIT"))
            self.assertTrue(m.credit)
            self.assertTrue(m.files)
            for f in m.files:
                self.assertRegex(f.sha256, r"^[0-9a-f]{64}$", f.name)
                self.assertGreater(f.size, 0)
                self.assertTrue(f.name.endswith(ALLOWED_SUFFIXES), f.name)
                self.assertNotIn("/", f.name)
                url = m.url(f)
                self.assertTrue(url.startswith(f"https://huggingface.co/{m.repo}/resolve/"
                                               f"{m.revision}/"), url)

    def test_sizes(self):
        self.assertAlmostEqual(MODELS["furry"].size / 1e9, 2.11, places=2)
        self.assertAlmostEqual(MODELS["anime"].size / 1e9, 1.26, places=2)


if __name__ == "__main__":
    unittest.main()
