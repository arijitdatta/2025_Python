from __future__ import annotations

from typing import Any

from audio_engine import AudioEngine
from llm_client import LLMClient, LLMError
from state_manager import Profile, StateError, StateManager


class StudyService:
    def __init__(self, state: StateManager, llm: LLMClient) -> None:
        self.state = state
        self.llm = llm

    def prepare_lesson(
        self,
        mode: str,
        *,
        furigana: bool = True,
        romaji: bool = True,
    ) -> tuple[Profile, dict[str, Any], dict[str, Any]]:
        if mode not in {"reading", "listening"}:
            raise StateError("Lesson mode must be reading or listening.")
        profile, session = self.state.load_active_session()
        if mode == "reading":
            instruction = (
                "Create a level-appropriate reading lesson as a JSON object with passage and a "
                "questions array. Include comprehension and nuance questions. For Japanese "
                "beginners respect the requested furigana and romaji options."
            )
            extra_context = {
                "japanese_reading_aids": {"furigana": furigana, "romaji": romaji}
            }
        else:
            instruction = (
                "Create a spoken script/dialogue and 5 listening questions. Return JSON with "
                "script, title, and questions. Do not reveal the script before audio playback."
            )
            extra_context = None
        lesson = self.llm.complete(
            instruction,
            json_mode=True,
            extra_user_data=extra_context,
        )
        if not isinstance(lesson, dict):
            raise LLMError(f"{mode.title()} response was not a JSON object.")
        questions = lesson.get("questions")
        if not isinstance(questions, list) or not questions:
            raise LLMError(f"{mode.title()} response must contain a non-empty questions array.")
        if mode == "reading":
            passage = lesson.get("passage")
            if not isinstance(passage, str) or not passage.strip():
                raise LLMError("Reading response must contain a passage.")
        else:
            script = lesson.get("script")
            if not isinstance(script, str) or not script.strip():
                raise LLMError("Listening response did not contain a script.")
        return profile, session, lesson

    def play_listening(self, profile: Profile, lesson: dict[str, Any]) -> None:
        script = lesson.get("script")
        if not isinstance(script, str):
            raise LLMError("Listening response did not contain a script.")
        AudioEngine(self.state.config).speak(script, profile.language)

    def grade_reading(
        self,
        session: dict[str, Any],
        passage: str,
        questions: list[str],
        answers: list[str],
    ) -> str:
        feedback = self.llm.complete(
            "Grade the reading comprehension and nuance answers. Correct inaccuracies, explain "
            "the relevant language nuance, and give concise feedback.",
            extra_user_data={
                "passage": passage,
                "questions": questions,
                "answers": answers,
            },
        )
        self.state.record_classwork(
            session,
            "reading",
            {"questions": questions, "answers": answers, "feedback": feedback},
        )
        return feedback

    def grade_listening(
        self,
        session: dict[str, Any],
        lesson: dict[str, Any],
        answers: list[str],
    ) -> str:
        script = lesson.get("script")
        questions = lesson.get("questions")
        if not isinstance(script, str) or not isinstance(questions, list):
            raise LLMError("Listening lesson is missing its script or questions.")
        feedback = self.llm.complete(
            "Grade the listening answers using the hidden dialogue. Give concise correction and "
            "explanations. Return plain text.",
            extra_user_data={
                "dialogue": script,
                "questions": questions,
                "answers": answers,
            },
        )
        self.state.record_classwork(
            session,
            "listening",
            {"questions": questions, "answers": answers, "feedback": feedback},
        )
        return feedback

    def speaking_practice(self, session: dict[str, Any]) -> tuple[str, str]:
        transcript = AudioEngine(self.state.config).record_and_transcribe()
        feedback = self.llm.complete(
            "Critique the learner's transcribed speech for phrasing, grammar, register and likely "
            "pronunciation issues. Do not claim to hear audio; the input is an offline transcription.",
            extra_user_data={"transcription": transcript},
        )
        self.state.record_classwork(
            session,
            "speaking",
            {"transcription": transcript, "feedback": feedback},
        )
        return transcript, feedback

    def run_diagnostic(self, answers: list[str]) -> dict[str, Any]:
        profile, _ = self.state.load_active()
        if profile.track_type != "refresher" or profile.language.casefold() != "german":
            raise StateError("The C1/C2 diagnostic is available for a German refresher profile.")
        questions = self.state.diagnostic_questions()
        if len(answers) != len(questions) or any(not answer.strip() for answer in answers):
            raise StateError("Please answer all 15 diagnostic questions.")
        result = self.llm.complete(
            "Assess this learner's diagnostic responses. Return JSON with overall_cefr, "
            "strengths (array), rusty_areas (array), and per_question (array of objects with "
            "question, feedback, and score_0_to_2). Be specific about Konjunktiv I/II, "
            "Nominalisierung, idioms, stylistic nuance, and register where relevant.",
            json_mode=True,
            extra_user_data={"questions": questions, "answers": answers},
        )
        if not isinstance(result, dict):
            raise LLMError("Diagnostic response was not a JSON object.")
        self.state.save_diagnostic(result)
        return result

    def grade_homework(self, submission: str) -> dict[str, Any]:
        if not submission.strip():
            raise StateError("Homework submission cannot be empty.")
        _, session = self.state.load_active_session()
        grade = self.llm.complete(
            "Grade the homework strictly at the session's target CEFR standard. Return a JSON "
            "object with grade, summary, errors (each has error_type, excerpt, explanation, "
            "remediation_drills as an array), and action_steps (array). Be precise and quote "
            "exact learner errors.",
            json_mode=True,
            extra_user_data={"homework_submission": submission},
        )
        if not isinstance(grade, dict):
            raise LLMError("Homework grading response was not a JSON object.")
        self.state.complete_active_session(session, grade, submission)
        return grade
