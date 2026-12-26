import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import keyboard_relay as relay


class TextPreparationTests(unittest.TestCase):
    def test_clean_text_normalizes_newlines_and_preserves_emoji_joiners(self):
        source = "\ufeffA\r\nB\rC\u200d\ufe0f\t  "
        self.assertEqual(
            relay.clean_text(source, remove_invisible=True, trim_trailing=True),
            "A\nB\nC\u200d\ufe0f",
        )

    def test_cleaning_is_lossless_by_default_except_newline_normalization(self):
        source = "\ufeffمی\u200cروم 👩\u200d💻\u2060\u200b  \r\n"
        self.assertEqual(relay.clean_text(source), source.replace("\r\n", "\n"))

    def test_opt_in_cleanup_preserves_language_and_emoji_joiners(self):
        source = "\ufeffمی\u200cروم 👩\u200d💻\u2060\u200b  \n"
        self.assertEqual(
            relay.clean_text(source, remove_invisible=True, trim_trailing=True),
            "می\u200cروم 👩\u200d💻\u2060\n",
        )

    def test_plain_mode_normalizes_all_newline_forms(self):
        self.assertEqual(
            relay.iter_output_actions("a\rb\r\nc\n", "unicode", "unicode", False),
            [("char", c) for c in "a\nb\nc\n"],
        )

    def test_unicode_astral_and_combining_characters_are_preserved(self):
        source = "😀𠀀e\u0301👩\u200d💻"
        actions = relay.iter_output_actions(source, "unicode", "unicode", False)
        self.assertEqual("".join(value for kind, value in actions), source)
        self.assertEqual(len(actions), len(source))

    def test_plain_mode_maps_newline_and_tab_as_configured(self):
        self.assertEqual(
            relay.iter_output_actions("a\nb\tc", "enter", "key", False),
            [("char", "a"), ("key", relay.KEY_ENTER), ("char", "b"), ("key", relay.KEY_TAB), ("char", "c")],
        )

    def test_program_mode_inserts_indent_clear_between_lines(self):
        self.assertEqual(
            relay.iter_output_actions("x\n  y\n", "enter", "unicode", True),
            [
                ("char", "x"),
                ("key", relay.KEY_ENTER),
                ("key", relay.KEY_CLEAR_AUTO_INDENT),
                ("char", " "),
                ("char", " "),
                ("char", "y"),
                ("key", relay.KEY_ENTER),
                ("key", relay.KEY_CLEAR_AUTO_INDENT),
            ],
        )

    def test_empty_input_has_no_actions(self):
        self.assertEqual(relay.iter_output_actions("", "enter", "unicode", False), [])


class EstimateTests(unittest.TestCase):
    def test_duration_is_non_negative_and_includes_delay(self):
        self.assertEqual(relay.estimate_duration_seconds(0, 3, 10, False, 0, False), 3)
        self.assertGreaterEqual(relay.estimate_duration_seconds(10, -3, 0, False, 0, False), 0)


class SettingsAndPersistenceTests(unittest.TestCase):
    def test_default_settings_never_opt_in_to_plaintext_history(self):
        settings = relay.validate_settings({})
        self.assertFalse(settings["save_history"])
        self.assertEqual(settings["interval"], 15)

    def test_rejects_nonfinite_invalid_and_out_of_range_numbers(self):
        for field, value in [
            ("delay", "nan"), ("delay", "inf"), ("delay", -1),
            ("interval", "invalid"), ("interval", 1001), ("interval", True),
            ("jitter", -1), ("jitter", 81), ("segment_size", 100.5),
        ]:
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                relay.validate_settings({field: value})

    def test_rejects_invalid_semantics_and_does_not_coerce_string_booleans(self):
        for field, value in [("tab_mode", "unknown"), ("newline_mode", "unknown"), ("save_history", "false")]:
            with self.subTest(field=field), self.assertRaises(ValueError):
                relay.validate_settings({field: value})

    def test_history_validates_age_shape_duplicates_and_future_timestamps(self):
        now = 1_700_000_000
        items = [
            None, {"content": 99},
            {"content": "expired", "timestamp": now - 8 * 86400},
            {"content": "future", "timestamp": now + 3600},
            {"content": "invalid", "timestamp": "nan"},
            {"content": "valid", "timestamp": now - 1},
            {"content": "valid", "timestamp": now - 2},
            {"content": "recent", "timestamp": now},
        ]
        kept = relay.sanitize_history(items, now=now)
        self.assertEqual([item["content"] for item in kept], ["recent", "valid"])
        self.assertEqual(relay.sanitize_history({"content": "wrong shape"}, now=now), [])

    def test_atomic_save_keeps_original_on_failed_replace_and_removes_temp(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "nested" / "config.json"
            relay.save_json(path, {"value": "original"})
            with patch.object(relay.os, "replace", side_effect=OSError("simulated write failure")):
                with self.assertRaises(OSError):
                    relay.save_json(path, {"value": "replacement"})
            self.assertEqual(json.loads(path.read_text(encoding="utf-8")), {"value": "original"})
            self.assertEqual(list(path.parent.glob("*.tmp")), [])

    def test_corrupt_json_loads_default_without_overwriting_evidence(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.json"
            path.write_text("{broken", encoding="utf-8")
            self.assertEqual(relay.load_json(path, {"default": True}), {"default": True})
            self.assertEqual(path.read_text(encoding="utf-8"), "{broken")


if __name__ == "__main__":
    unittest.main()
