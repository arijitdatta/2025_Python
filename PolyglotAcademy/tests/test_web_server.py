from __future__ import annotations

import threading
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from http.server import ThreadingHTTPServer

import requests

from web_server import AcademyApplication, RequestHandler


class WebServerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = TemporaryDirectory()
        self.token = "test-local-session-token"
        self.application = AcademyApplication(Path(self.temporary.name))
        handler = type(
            "TestRequestHandler",
            (RequestHandler,),
            {"application": self.application, "token": self.token},
        )
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.server.daemon_threads = True
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base_url = f"http://127.0.0.1:{self.server.server_port}"

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        self.temporary.cleanup()

    def test_browser_page_starts_and_api_requires_local_token(self) -> None:
        page = requests.get(f"{self.base_url}/", timeout=3)
        self.assertEqual(page.status_code, 200)
        self.assertIn(self.token, page.text)
        self.assertEqual(
            requests.get(f"{self.base_url}/api/state", timeout=3).status_code,
            403,
        )
        state = requests.get(
            f"{self.base_url}/api/state",
            headers={"X-Polyglot-Token": self.token},
            timeout=3,
        )
        self.assertEqual(state.status_code, 200)
        self.assertEqual(state.json()["profiles"], [])

    def test_profile_creation_works_through_the_ui_api(self) -> None:
        response = requests.post(
            f"{self.base_url}/api/profile/create",
            headers={
                "X-Polyglot-Token": self.token,
                "Origin": self.base_url,
                "Content-Type": "application/json",
            },
            json={"language": "Italian", "track_type": "zero_to_hero"},
            timeout=3,
        )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["profile"]["language"], "Italian")
        self.assertEqual(self.application.snapshot()["active_language"], "Italian")

    def test_local_model_setting_is_saved_per_profile(self) -> None:
        headers = {
            "X-Polyglot-Token": self.token,
            "Origin": self.base_url,
            "Content-Type": "application/json",
        }
        for language in ("German", "Japanese"):
            response = requests.post(
                f"{self.base_url}/api/profile/create",
                headers=headers,
                json={
                    "language": language,
                    "track_type": "refresher" if language == "German" else "zero_to_hero",
                },
                timeout=3,
            )
            self.assertEqual(response.status_code, 200, response.text)

        response = requests.post(
            f"{self.base_url}/api/settings",
            headers=headers,
            json={
                "backend_mode": "local",
                "local_model": "qwen-japanese",
                "recording_seconds": 15,
            },
            timeout=3,
        )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(self.application.snapshot()["profile"]["local_model"], "qwen-japanese")

        response = requests.post(
            f"{self.base_url}/api/profile/switch",
            headers=headers,
            json={"language": "German"},
            timeout=3,
        )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(self.application.snapshot()["profile"]["local_model"], "local-model")


if __name__ == "__main__":
    unittest.main()
