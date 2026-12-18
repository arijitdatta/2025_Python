from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from state_manager import is_german_language, StateError, StateManager


class StateManagerTests(unittest.TestCase):
    def test_german_language_aliases_are_recognized(self) -> None:
        self.assertTrue(is_german_language("German"))
        self.assertTrue(is_german_language("DE"))
        self.assertTrue(is_german_language("Deutsch"))
        self.assertFalse(is_german_language("Italian"))

    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.state = StateManager(Path(self.temporary.name))

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def test_creates_deterministic_profile_syllabus_and_active_state(self) -> None:
        profile = self.state.create_profile("Japanese", "zero_to_hero")
        loaded, syllabus = self.state.load_active()
        self.assertEqual(profile.current_cefr, "A1")
        self.assertEqual(loaded.language, "Japanese")
        self.assertEqual(syllabus["sessions"][0]["status"], "active")
        self.assertEqual(syllabus["sessions"][1]["status"], "locked")
        self.assertEqual(syllabus["sessions"][0]["week"], 1)
        self.assertEqual(syllabus["sessions"][1]["week"], 1)
        serialized = (Path(self.temporary.name) / "data/Japanese/profile.json").read_text()
        self.assertTrue(serialized.endswith("\n"))
        self.assertEqual(json.loads(serialized)["track_type"], "zero_to_hero")

    def test_homework_completes_only_active_session_and_updates_ledger(self) -> None:
        self.state.create_profile("Italian", "zero_to_hero")
        _, active = self.state.load_active_session()
        self.state.record_classwork(active, "reading", {"answers": ["A", "B"]})
        self.state.complete_active_session(
            active,
            {
                "grade": "B",
                "summary": "Good progress",
                "errors": [
                    {
                        "error_type": "grammar",
                        "excerpt": "la problema",
                        "explanation": "The noun is masculine.",
                        "remediation_drills": ["Practice il/la nouns."],
                    }
                ],
                "action_steps": ["Review articles"],
            },
            "la problema",
        )
        _, syllabus = self.state.load_active()
        ledger = json.loads((Path(self.temporary.name) / "data/Italian/mistake_ledger.json").read_text())
        self.assertEqual(syllabus["sessions"][0]["status"], "completed")
        self.assertEqual(syllabus["sessions"][1]["status"], "active")
        self.assertEqual(ledger["mistakes"][0]["frequency"], 1)
        history = json.loads(
            (Path(self.temporary.name) / "data/Italian/history/week_01_session_01.json").read_text()
        )
        self.assertEqual(history["completed_classwork"][0]["mode"], "reading")
        with self.assertRaises(StateError):
            self.state.complete_active_session(active, {}, "second attempt")

    def test_refresher_diagnostic_has_fifteen_questions(self) -> None:
        self.state.create_profile("German", "refresher")
        self.assertEqual(len(self.state.diagnostic_questions()), 15)
        self.state.save_diagnostic({"overall_cefr": "C1", "rusty_areas": ["Konjunktiv II"]})
        _, syllabus = self.state.load_active()
        self.assertIn("Konjunktiv II", syllabus["sessions"][0]["topic"])
        self.assertEqual(syllabus["sessions"][0]["status"], "active")


if __name__ == "__main__":
    unittest.main()
