import tempfile
import unittest
from datetime import date
from pathlib import Path
from urllib.parse import parse_qs, urlparse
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

    @patch.object(app, "search_images")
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

    @patch.object(app.json, "load")
    @patch.object(app, "urlopen")
    def test_search_openverse_uses_public_api_and_maps_license(self, urlopen, load):
        load.return_value = {
            "results": [
                {
                    "title": "Clear Wine Glasses",
                    "thumbnail": "https://api.openverse.org/image/thumb/",
                    "foreign_landing_url": "https://www.flickr.com/photos/example/1",
                    "creator": "Photographer",
                    "license": "by-nc",
                    "license_version": "2.0",
                }
            ]
        }

        images = app.search_openverse("Clear wine glasses")

        self.assertEqual(len(images), 1)
        self.assertEqual(images[0]["license"], "CC BY-NC 2.0")
        self.assertEqual(images[0]["source"], "Openverse")
        req = urlopen.call_args.args[0]
        self.assertTrue(req.full_url.startswith(app.OPENVERSE_API))
        self.assertNotIn("Authorization", req.headers)

    @patch.object(app, "search_openverse")
    @patch.object(app, "search_commons")
    def test_search_images_combines_sources_without_duplicate_source_pages(
        self, commons_search, openverse_search
    ):
        commons_search.return_value = [
            {"url": "https://example.test/1.jpg", "page_url": "https://example.test/1"}
        ]
        openverse_search.return_value = [
            {"url": "https://example.test/1.jpg", "page_url": "https://example.test/1"},
            {"url": "https://example.test/2.jpg", "page_url": "https://example.test/2"},
        ]

        images = app.search_images("Wine glasses")

        self.assertEqual(
            [image["page_url"] for image in images],
            ["https://example.test/1", "https://example.test/2"],
        )

    @patch.object(app, "search_openverse", return_value=[
        {"url": "https://example.test/image.jpg", "page_url": "https://example.test/image"}
    ])
    @patch.object(app, "search_commons", side_effect=OSError("Commons unavailable"))
    def test_search_images_keeps_results_if_one_provider_is_unavailable(
        self, commons_search, openverse_search
    ):
        images = app.search_images("Wine glasses")

        self.assertEqual(len(images), 1)
        self.assertEqual(images[0]["page_url"], "https://example.test/image")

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

    @patch.object(app.json, "load")
    @patch.object(app, "urlopen")
    def test_search_commons_retries_without_scene_details(self, urlopen, load):
        load.side_effect = [
            {"query": {}},
            {
                "query": {
                    "pages": [
                        {
                            "title": "File:Wine glasses.jpg",
                            "imageinfo": [
                                {
                                    "thumburl": "https://example.test/wine-glasses.jpg",
                                    "descriptionurl": "https://commons.wikimedia.org/wiki/File:Wine_glasses.jpg",
                                }
                            ],
                        }
                    ]
                }
            },
        ]

        images = app.search_commons("Clear wine glasses in warm sunlight")

        self.assertEqual(len(images), 1)
        self.assertEqual(images[0]["title"], "File:Wine glasses.jpg")
        requests = [call.args[0] for call in urlopen.call_args_list]
        queries = [
            parse_qs(urlparse(req.full_url).query)["gsrsearch"][0]
            for req in requests
        ]
        self.assertEqual(
            queries,
            [
                "filetype:bitmap Clear wine glasses in warm sunlight",
                "filetype:bitmap Clear wine glasses",
            ],
        )

    def test_search_failure_is_shown_without_saving_a_session(self):
        with patch.object(app, "search_images", side_effect=OSError("network unavailable")):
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
