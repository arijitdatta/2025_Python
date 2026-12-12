from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import requests

from state_manager import Profile, StateManager
from update_checker import UpdateChecker


class UpdateCheckerTests(unittest.TestCase):
    def test_reports_revision_change_and_keeps_stored_checksum(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            state = StateManager(Path(temporary))
            config = state.ensure_config()
            config.update(
                {
                    "last_known_remote_revision": "old-revision",
                    "local_model_sha256": "abc123",
                }
            )
            state.save_config(config)
            response = Mock()
            response.json.return_value = {
                "sha": "new-revision",
                "lastModified": "2026-12-12T10:00:00Z",
                "siblings": [
                    {"rfilename": "model.gguf", "lfs": {"oid": "abc123"}}
                ],
            }
            with patch("update_checker.requests.get", return_value=response):
                result = UpdateChecker(state).check(
                    Profile("German", "refresher", "C2", hf_repo_id="org/model", hf_file="model.gguf")
                )
            self.assertIsNotNone(result)
            self.assertTrue(result.update_available)
            self.assertEqual(state.config["local_model_sha256"], "abc123")

    def test_network_failure_is_non_blocking_offline_result(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            state = StateManager(Path(temporary))
            with patch(
                "update_checker.requests.get",
                side_effect=requests.ConnectionError("offline"),
            ):
                result = UpdateChecker(state).check(
                    Profile("Italian", "zero_to_hero", "A1", hf_repo_id="org/model")
                )
            self.assertIsNotNone(result)
            self.assertTrue(result.offline)
            self.assertFalse(result.update_available)


if __name__ == "__main__":
    unittest.main()
