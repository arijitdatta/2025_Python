from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from llm_client import LLMClient
from state_manager import StateManager


class LLMClientTests(unittest.TestCase):
    def test_json_request_injects_fresh_profile_session_and_mistakes(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            state = StateManager(Path(temporary))
            state.create_profile("German", "refresher")
            state.set_profile_local_model("euro-language-model")
            state._update_ledger(
                [
                    {
                        "error_type": "grammar",
                        "excerpt": "Ich würde gegangen sein",
                        "explanation": "Use the correct auxiliary.",
                        "remediation_drills": ["Practice Konjunktiv II."],
                    }
                ]
            )
            response = Mock()
            response.json.return_value = {
                "choices": [{"message": {"content": '{"overall_cefr": "C1"}'}}]
            }
            with patch("llm_client.requests.post", return_value=response) as post:
                result = LLMClient(state).complete("Assess placement", json_mode=True)

            self.assertEqual(result, {"overall_cefr": "C1"})
            payload = post.call_args.kwargs["json"]
            self.assertEqual(payload["model"], "euro-language-model")
            self.assertEqual(payload["response_format"], {"type": "json_object"})
            system_prompt = payload["messages"][0]["content"]
            self.assertIn('"language": "German"', system_prompt)
            self.assertIn('"status": "active"', system_prompt)
            self.assertIn("Ich würde gegangen sein", system_prompt)


if __name__ == "__main__":
    unittest.main()
