from __future__ import annotations

from typing import Any

from audio_engine import AudioEngine
from llm_client import LLMClient, LLMError
from state_manager import is_german_language, Profile, StateError, StateManager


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
            if (
                profile.language.casefold() == "italian"
                and profile.current_cefr == "A1"
                and session.get("week") == 1
                and session.get("session") == 1
            ):
                lesson = {
                    "title": "First Italian words: greetings and thanks",
                    "passage": "Ciao. Buongiorno. Grazie.",
                    "teaching_notes": (
                        "You are learning three useful greetings/thanks. Listen to each phrase, "
                        "read its English meaning, and repeat it. No prior Italian knowledge is assumed."
                    ),
                    "glossary": [
                        {"target": "Ciao", "meaning": "Hello / Hi", "pronunciation": "CHOW"},
                        {"target": "Buongiorno", "meaning": "Good morning / Good day", "pronunciation": "bwon-JOR-no"},
                        {"target": "Grazie", "meaning": "Thank you", "pronunciation": "GRAH-tsyeh"},
                    ],
                    "questions": [
                        "Which taught word means “Hello / Hi”?",
                        "Which taught word means “Thank you”?",
                    ],
                }
                return profile, session, lesson
            instruction = (
                "Create a beginner reading lesson as a JSON object. Teach before testing. "
                "Use the authoritative active syllabus topic and current CEFR level; do not "
                "introduce a later or unrelated lesson. For a true beginner (A1/zero prior "
                "knowledge), use 3-5 target-language words or phrases only, plus English "
                "translations and pronunciation guidance. Do not use a title or passage filled "
                "with unfamiliar words. Include: title, a very short passage, teaching_notes "
                "(an English explanation of what is being taught), glossary (objects with "
                "target, meaning, and pronunciation), and 2-3 optional very easy recall "
                "questions whose answers are directly in the taught passage/glossary. "
                "Write question prompts in English and allow English answers. Do not ask "
                "the learner to infer, translate unseen vocabulary, or answer in the target "
                "language. For Japanese beginners respect requested furigana and romaji."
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
        normalized_questions = []
        for index, question in enumerate(questions):
            if isinstance(question, str) and question.strip():
                normalized_questions.append(question.strip())
            elif isinstance(question, dict):
                text = next(
                    (
                        question[key].strip()
                        for key in ("question", "prompt", "text", "question_text")
                        if isinstance(question.get(key), str) and question[key].strip()
                    ),
                    "",
                )
                if text:
                    normalized_questions.append(text)
            if len(normalized_questions) <= index:
                raise LLMError(f"{mode.title()} question {index + 1} has no readable prompt.")
        lesson["questions"] = normalized_questions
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
        if profile.track_type != "refresher" or not is_german_language(profile.language):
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
