import json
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
            patch.object(
                app,
                "stream_completion",
                side_effect=lambda *_args: iter(["This is not JSON."]),
            ) as stream_mock,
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
        self.assertEqual(stream_mock.call_count, 2)
        self.assertIn("retained", outputs[-1][0]["value"])
        self.assertIn("invalid continuity data after retry", outputs[-1][0]["value"])
        self.assertIn("Enter your master password", outputs[-1][0]["value"])
        self.assertEqual(outputs[-1][1]["value"], "")
        self.assertTrue(outputs[-1][1]["visible"])
        self.assertTrue(outputs[-1][2]["visible"])
        self.assertFalse(outputs[-1][3]["visible"])
        self.assertEqual(outputs[-1][4:8], ("", "", "", []))
        self.assertFalse(outputs[-1][9]["visible"])
        self.assertIn("background:#000", outputs[0][9]["value"])

        with (
            patch.object(app, "count_messages_tokens", return_value=80),
            patch.object(app, "check_llm_led", return_value="connected"),
        ):
            resumed = list(app.start_session("test-password"))
        self.assertEqual(
            resumed[-1][7],
            [
                {"role": "user", "content": "We find a hidden map."},
                {"role": "assistant", "content": "The map reveals a route."},
            ],
        )

    def test_successful_end_session_commits_compact_summary(self):
        old_summary = " ".join(f"oldfact{index}" for index in range(400))
        self.seed_vault_and_journal(summary=old_summary)
        compact_summary = " ".join(f"fact{index}" for index in range(230))
        continuity_state = {
            "current_scene": "At the edge of the northern forest.",
            "characters": ["Mira is carrying the map."],
            "established_facts": ["The map reveals a route."],
            "open_threads": ["Who made the map?"],
        }
        memory_update = (
            "The continuity update is:\n```json\n"
            + json.dumps(
                {"recap": compact_summary, "continuity_state": continuity_state}
            )
            + "\n```"
        )

        with (
            patch.object(app, "tokenize_text", return_value=80),
            patch.object(
                app,
                "stream_completion",
                side_effect=[iter(["not JSON"]), iter([memory_update])],
            ) as stream_mock,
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
        self.assertEqual(
            saved["storyline_episodes"],
            "E1 - At the edge of the northern forest.",
        )
        self.assertEqual(saved["continuity_state"], continuity_state)
        self.assertEqual(saved["history"], [])
        self.assertEqual(len(saved["event_archive_index"]), 1)
        archived_id = saved["event_archive_index"][0]["id"]
        archived_history = app.load_archive_session(
            "test-password", archived_id
        )["history"]
        self.assertEqual(archived_history[0]["content"], "We find a hidden map.")
        archive_file = app.archive_file_path(archived_id)
        with open(archive_file, "rb") as archive:
            self.assertNotIn(b"We find a hidden map.", archive.read())
        self.assertFalse(os.path.exists(app.PENDING_FILE))
        self.assertIn("saved", outputs[-1][0]["value"])
        self.assertEqual(stream_mock.call_count, 2)

    def test_episode_log_keeps_prior_episodes_and_adds_one_line(self):
        episode_log = app.append_episode_line(
            "E1 - The first clue.", "The signal returns."
        )
        self.assertEqual(
            episode_log,
            "E1 - The first clue.\nE2 - The signal returns.",
        )

    def test_start_moves_legacy_episode_log_into_storyline_panel(self):
        self.seed_vault_and_journal(
            summary="The journey begins.\n\n[EPISODE LOG]\nE1 - A hidden map appears."
        )

        with (
            patch.object(app, "count_messages_tokens", return_value=80),
            patch.object(app, "check_llm_led", return_value="connected"),
        ):
            outputs = list(app.start_session("test-password"))

        self.assertEqual(outputs[-1][6], "The journey begins.")
        self.assertEqual(outputs[-1][12], "E1 - A hidden map appears.")
        self.assertEqual(
            app.load_pending_journal("test-password")["base_summary"],
            "The journey begins.",
        )

    def test_scene_generator_saves_a_hidden_synopsis_free_opening(self):
        self.seed_vault_and_journal()
        vault = app.load_encrypted_db("test-password")
        vault["storyline_episodes"] = "E1 - The map appeared beneath the ice."
        app.save_encrypted_db("test-password", vault)
        opening = "A bell rings beneath the frozen lake. Mira turns toward you. "
        opening += "Something answers from under the ice."

        with (
            patch.object(app, "count_messages_tokens", return_value=80),
            patch.object(
                app,
                "stream_completion",
                return_value=iter([opening]),
            ) as stream_mock,
        ):
            outputs = list(
                app.generate_scene(
                    "test-password",
                    [],
                    "A character",
                    "A storyline",
                    "Previous summary.",
                )
            )

        saved = app.load_pending_journal("test-password")
        self.assertEqual(saved["history"][-1], {"role": "assistant", "content": opening})
        self.assertEqual(outputs[-1][0], saved["history"])
        self.assertEqual(outputs[-1][1]["value"], "A new scene unfolds.")
        self.assertFalse(outputs[-1][2]["visible"])
        prompt = stream_mock.call_args.args[0]
        self.assertIn("Previous summary.", prompt)
        self.assertIn("A storyline", prompt)
        self.assertIn("[EPISODE PROGRESSION]", prompt)
        self.assertIn("E1 - The map appeared beneath the ice.", prompt)
        self.assertIn("Do not explain the scene", prompt)
        self.assertEqual(stream_mock.call_args.kwargs["temperature"], 0.85)

    def test_bored_command_routes_to_end_session_without_chatting(self):
        end_result = tuple(range(10))
        with (
            patch.object(app, "end_session", return_value=iter([end_result])) as end_mock,
            patch.object(app, "chat_step") as chat_mock,
        ):
            outputs = list(
                app.handle_message(
                    " [BORED] ",
                    [],
                    "test-password",
                    "A character",
                    "A storyline",
                    "Previous summary.",
                )
            )

        end_mock.assert_called_once_with(
            "test-password",
            "A character",
            "A storyline",
            "Previous summary.",
            [],
        )
        chat_mock.assert_not_called()
        self.assertEqual(outputs[0][:11], ("", 7, 0, 1, 2, 3, 4, 5, 6, 8, 9))
        self.assertEqual(len(outputs[0]), 12)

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
            any("Wait condensing existing story so far" in output[11]["value"]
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

    def test_chat_retrieves_relevant_encrypted_archived_event(self):
        self.seed_vault_and_journal()
        archived_history = [
            {
                "role": "user",
                "content": "Mira hides the silver compass beneath the broken clock.",
            },
            {
                "role": "assistant",
                "content": "The broken clock conceals the compass.",
            },
        ]
        app.save_archive_session("test-password", "older-session", archived_history)
        vault = app.load_encrypted_db("test-password")
        vault["storyline_episodes"] = "E1 - The compass was hidden."
        vault["event_archive_index"] = [
            {
                "id": "older-session",
                "keywords": app.archive_keywords(archived_history),
            }
        ]
        app.save_encrypted_db("test-password", vault)
        sent_messages = []

        def capture_request(_url, **kwargs):
            sent_messages.extend(kwargs["json"]["messages"])
            return FakeStreamingResponse()

        with (
            patch.object(app, "count_messages_tokens", return_value=100),
            patch.object(app.requests, "post", side_effect=capture_request),
        ):
            list(
                app.chat_step(
                    "Where did Mira hide the silver compass?",
                    [],
                    "test-password",
                    "A character",
                    "A storyline",
                    "Previous summary.",
                )
            )

        system_prompt = sent_messages[0]["content"]
        self.assertIn("[RELEVANT PAST EVENTS]", system_prompt)
        self.assertIn("broken clock", system_prompt)
        self.assertNotIn("E1 - The compass was hidden.", system_prompt)

    def test_chat_drops_lower_ranked_memories_to_stay_within_context_budget(self):
        self.seed_vault_and_journal()
        archived_sessions = [
            ("lowest", "Mira compass MEMORY_LOWEST"),
            ("middle", "Mira silver compass MEMORY_MIDDLE"),
            ("highest", "Mira hide silver compass MEMORY_HIGHEST"),
        ]
        archive_index = []
        for session_id, event in archived_sessions:
            history = [
                {
                    "role": "user",
                    "content": (event + " filler " * 200)[:900],
                },
                {
                    "role": "assistant",
                    "content": (event + " filler " * 200)[:900],
                },
            ]
            app.save_archive_session("test-password", session_id, history)
            archive_index.append(
                {"id": session_id, "keywords": app.archive_keywords(history)}
            )
        vault = app.load_encrypted_db("test-password")
        vault["event_archive_index"] = archive_index
        app.save_encrypted_db("test-password", vault)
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
                    "Where did Mira hide the silver compass?",
                    [],
                    "test-password",
                    "A character",
                    "A storyline",
                    "Previous summary.",
                )
            )

        system_prompt = sent_messages[0]["content"]
        self.assertIn("MEMORY_HIGHEST", system_prompt)
        self.assertNotIn("MEMORY_LOWEST", system_prompt)
        self.assertLessEqual(
            count_tokens(sent_messages),
            app.CONTEXT_SIZE - app.CHAT_MAX_TOKENS - app.CONTEXT_SAFETY_TOKENS,
        )


if __name__ == "__main__":
    unittest.main()
