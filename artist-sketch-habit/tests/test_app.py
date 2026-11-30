import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

import app


class SketchHabitTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "test.sqlite3"
        self.database_patch = patch.object(app, "DATABASE", self.db_path)
        self.database_patch.start()
        self.client = app.app.test_client()

    def tearDown(self):
        self.database_patch.stop()
        self.temp_dir.cleanup()

    def test_subject_selection_skips_recently_used_subjects(self):
        day = date(2026, 11, 30)
        first = app.choose_subject(day, set())
        self.assertIsNotNone(first)

        second = app.choose_subject(day, {first[1].casefold()})
        self.assertIsNotNone(second)
        self.assertNotEqual(first[1], second[1])

    @patch.object(app, "search_commons")
    def test_same_date_reuses_saved_subject_and_images(self, search):
        search.return_value = [
            {"title": "Image", "url": "https://example.test/image.jpg",
             "page_url": "https://commons.wikimedia.org/wiki/File:Image.jpg",
             "credit": "Artist", "license": "CC BY"}
        ]
        first = self.client.post("/", data={"sketch_date": "2026-11-30"})
        second = self.client.post("/", data={"sketch_date": "2026-11-30"})

        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 200)
        self.assertEqual(search.call_count, 1)
        self.assertIn(b"1 references", second.data)

    def test_recent_subject_is_excluded_for_six_month_window(self):
        connection = app.connect_db()
        try:
            connection.execute(
                "INSERT INTO sessions (sketch_date, theme, subject, images_json) VALUES (?, ?, ?, ?)",
                ("2026-10-01", "Landscape", "Misty mountain lake", "[]"),
            )
            used = app.recently_used_subjects(connection, date(2026, 11, 30))
        finally:
            connection.close()

        self.assertIn("misty mountain lake", used)

    def test_search_failure_is_shown_without_saving_a_session(self):
        with patch.object(app, "search_commons", side_effect=OSError("network unavailable")):
            response = self.client.post("/", data={"sketch_date": "2026-11-30"})

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Image search failed", response.data)
        connection = app.connect_db()
        try:
            count = connection.execute("SELECT COUNT(*) FROM sessions").fetchone()[0]
        finally:
            connection.close()
        self.assertEqual(count, 0)


if __name__ == "__main__":
    unittest.main()
