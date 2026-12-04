import os
import tempfile
import unittest
from unittest.mock import patch

import story_vault_app as app


class FakeStreamingResponse:
    def raise_for_status(self):
        pass

    def iter_lines(self):
        yield b'data: {"choices":[{"delta":{"content":"The reply is saved."}}]}'
        yield b"data: [DONE]"


class StoryVaultPersistenceTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.old_db_file = app.DB_FILE
        self.old_pending_file = app.PENDING_FILE
        self.old_salt_file = app.SALT_FILE
        app.DB_FILE = os.path.join(self.temp_dir.name, "story_vault.enc")
        app.PENDING_FILE = os.path.join(self.temp_dir.name, "story_vault.enc.pending")
        app.SALT_FILE = os.path.join(self.temp_dir.name, "vault.salt")
        app.get_cipher.cache_clear()

    def tearDown(self):
        app.DB_FILE = self.old_db_file
        app.PENDING_FILE = self.old_pending_file
        app.SALT_FILE = self.old_salt_file
        app.get_cipher.cache_clear()
        self.temp_dir.cleanup()

    def seed_vault_and_journal(self, summary="Previous summary."):
        app.save_encrypted_db(
            "test-password",
            {
                "character_card": "A character",
                "storyline_card": "A storyline",
                "story_so_far": summary,
                "history": [],
            },
        )
        app.save_pending_journal(
            "test-password",
            {
                "id": "test-session",
                "base_summary": summary,
                "character_card": "A character",
                "storyline_card": "A storyline",
                "history": [
                    {"role": "user", "content": "We find a hidden map."},
                    {"role": "assistant", "content": "The map reveals a route."},
                ],
            },
        )

    def test_failed_summary_keeps_encrypted_transcript_and_old_summary(self):
        self.seed_vault_and_journal()

        with (
            patch.object(app, "tokenize_text", return_value=80),
            patch.object(app, "stream_completion", side_effect=RuntimeError("offline")),
        ):
            outputs = list(
                app.end_session(
                    "test-password",
                    "A character",
                    "A storyline",
                    "Previous summary.",
                    [
                        {"role": "user", "content": "We find a hidden map."},
                        {"role": "assistant", "content": "The map reveals a route."},
                    ],
                )
            )

        self.assertTrue(os.path.exists(app.PENDING_FILE))
        self.assertEqual(
            app.load_encrypted_db("test-password")["story_so_far"],
            "Previous summary.",
        )
        self.assertIn("retained", outputs[-1][0]["value"])

    def test_successful_end_session_commits_compact_summary(self):
        old_summary = " ".join(f"oldfact{index}" for index in range(400))
        self.seed_vault_and_journal(summary=old_summary)
        compact_summary = " ".join(f"fact{index}" for index in range(230))

        with (
            patch.object(app, "tokenize_text", return_value=80),
            patch.object(
                app,
                "stream_completion",
                side_effect=lambda *_args: iter([compact_summary]),
            ),
        ):
            outputs = list(
                app.end_session(
                    "test-password",
                    "A character",
                    "A storyline",
                    old_summary,
                    [
                        {"role": "user", "content": "We find a hidden map."},
                        {"role": "assistant", "content": "The map reveals a route."},
                    ],
                )
            )

        saved = app.load_encrypted_db("test-password")
        self.assertEqual(saved["story_so_far"], compact_summary)
        self.assertEqual(saved["history"], [])
        self.assertFalse(os.path.exists(app.PENDING_FILE))
        self.assertIn("saved", outputs[-1][0]["value"])

    def test_startup_compacts_legacy_summary_and_restores_pending_history(self):
        old_summary = " ".join(f"detail{index}" for index in range(400))
        self.seed_vault_and_journal(summary=old_summary)
        app.save_pending_journal(
            "test-password",
            {
                "id": "test-session",
                "base_summary": old_summary,
                "character_card": "A character",
                "storyline_card": "A storyline",
                "history": [{"role": "user", "content": "A saved turn."}],
            },
        )
        compact_summary = " ".join(f"important{index}" for index in range(250))

        def count_startup_prompt(messages):
            content = messages[0]["content"]
            return 3000 if messages[0]["role"] == "system" and old_summary in content else 80

        with (
            patch.object(app, "count_messages_tokens", side_effect=count_startup_prompt),
            patch.object(app, "check_llm_led", return_value="connected"),
            patch.object(
                app,
                "stream_completion",
                side_effect=lambda *_args: iter([compact_summary]),
            ),
        ):
            outputs = list(app.start_session("test-password"))

        final = outputs[-1]
        self.assertEqual(final[6], compact_summary)
        self.assertGreater(len(final[6].split()), 220)
        self.assertEqual(final[7], [{"role": "user", "content": "A saved turn."}])
        self.assertEqual(
            app.load_pending_journal("test-password")["base_summary"], compact_summary
        )
        self.assertTrue(
            any("Wait condensing existing story so far" in output[-1]["value"]
                for output in outputs[:-1])
        )

    def test_chat_saves_the_complete_turn_to_the_encrypted_journal(self):
        self.seed_vault_and_journal()

        with (
            patch.object(app, "count_messages_tokens", return_value=100),
            patch.object(app.requests, "post", return_value=FakeStreamingResponse()),
        ):
            outputs = list(
                app.chat_step(
                    "We take the northern path.",
                    [],
                    "test-password",
                    "A character",
                    "A storyline",
                    "Previous summary.",
                )
            )

        saved = app.load_pending_journal("test-password")
        self.assertEqual(saved["history"][-2]["content"], "We take the northern path.")
        self.assertEqual(saved["history"][-1]["content"], "The reply is saved.")
        self.assertEqual(outputs[-1][1][-1]["content"], "The reply is saved.")

    def test_chat_trims_old_context_to_leave_room_for_the_reply(self):
        self.seed_vault_and_journal()
        history = [
            {
                "role": "user" if index % 2 == 0 else "assistant",
                "content": f"turn-{index} " + ("story " * 300),
            }
            for index in range(12)
        ]
        sent_messages = []

        def count_tokens(messages):
            return sum(len(message["content"]) for message in messages)

        def capture_request(_url, **kwargs):
            sent_messages.extend(kwargs["json"]["messages"])
            return FakeStreamingResponse()

        with (
            patch.object(app, "count_messages_tokens", side_effect=count_tokens),
            patch.object(app.requests, "post", side_effect=capture_request),
        ):
            list(
                app.chat_step(
                    "Continue the story.",
                    history,
                    "test-password",
                    "A character",
                    "A storyline",
                    "Previous summary.",
                )
            )

        self.assertLess(len(sent_messages), 12)
        self.assertLessEqual(
            count_tokens(sent_messages),
            app.CONTEXT_SIZE - app.CHAT_MAX_TOKENS - app.CONTEXT_SAFETY_TOKENS,
        )
        self.assertIn("Continue the story.", sent_messages[-1]["content"])


if __name__ == "__main__":
    unittest.main()
