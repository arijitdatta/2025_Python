from __future__ import annotations

import json
import os
import secrets
import threading
import webbrowser
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable
from urllib.parse import parse_qs, urlparse

from llm_client import LLMClient
from state_manager import is_german_language, StateError, StateManager
from study_service import StudyService
from update_checker import UpdateChecker


ROOT = Path(__file__).resolve().parent
WEB_DIR = ROOT / "web"
MAX_REQUEST_BYTES = 2 * 1024 * 1024


class JobStore:
    def __init__(self) -> None:
        self._jobs: dict[str, dict[str, Any]] = {}
        self._lock = threading.Lock()

    def start(self, work: Callable[[], Any]) -> str:
        job_id = secrets.token_urlsafe(16)
        with self._lock:
            self._jobs[job_id] = {"status": "running", "result": None, "error": None}

        def run() -> None:
            try:
                result = work()
            except Exception as exc:
                record = {"status": "error", "result": None, "error": str(exc)}
            else:
                record = {"status": "done", "result": result, "error": None}
            with self._lock:
                self._jobs[job_id] = record

        threading.Thread(target=run, daemon=True).start()
        return job_id

    def get(self, job_id: str) -> dict[str, Any]:
        with self._lock:
            result = self._jobs.get(job_id)
            if result is None:
                raise StateError("That operation has expired. Please try again.")
            return dict(result)


class AcademyApplication:
    def __init__(self, root: Path = ROOT) -> None:
        self.state = StateManager(root)
        self.llm = LLMClient(self.state)
        self.study = StudyService(self.state, self.llm)
        self.jobs = JobStore()
        self._lessons: dict[str, dict[str, Any]] = {}
        self._lessons_lock = threading.Lock()

    def snapshot(self) -> dict[str, Any]:
        profiles = [asdict(profile) for profile in self.state.list_profiles()]
        profile = self.state.try_load_active_profile()
        syllabus: dict[str, Any] | None = None
        ledger: dict[str, Any] = {"mistakes": []}
        active_session: dict[str, Any] | None = None
        if profile:
            _, syllabus = self.state.load_active()
            active_session = next(
                (session for session in syllabus["sessions"] if session["status"] == "active"),
                None,
            )
            ledger_path = self.state.data_dir / profile.language / "mistake_ledger.json"
            ledger = json.loads(ledger_path.read_text(encoding="utf-8"))
        config = self.state.config
        return {
            "profiles": profiles,
            "active_language": profile.language if profile else None,
            "profile": asdict(profile) if profile else None,
            "syllabus": syllabus,
            "active_session": active_session,
            "mistakes": ledger.get("mistakes", []),
            "gemini_api_key_configured": bool(os.getenv("GEMINI_API_KEY")),
            "gemini": self.llm.gemini_status(),
            "diagnostic_questions": (
                self.state.diagnostic_questions()
                if profile
                and profile.track_type == "refresher"
                and is_german_language(profile.language)
                else []
            ),
            "config": config,
        }

    def create_job(self, payload: dict[str, Any]) -> str:
        action = payload.get("action")
        if action == "lesson":
            mode = payload.get("mode")
            if mode not in {"reading", "listening"}:
                raise StateError("Choose Reading or Listening.")
            return self.jobs.start(lambda: self._prepare_lesson(mode, payload))
        if action == "listen":
            lesson_id = self._lesson_id(payload)
            return self.jobs.start(lambda: self._play_lesson(lesson_id))
        if action == "grade":
            lesson_id = self._lesson_id(payload)
            answers = payload.get("answers")
            if not isinstance(answers, list) or not all(isinstance(answer, str) for answer in answers):
                raise StateError("Submit a text answer for each question.")
            return self.jobs.start(lambda: self._grade_lesson(lesson_id, answers))
        if action == "speaking":
            return self.jobs.start(self._speaking_practice)
        if action == "diagnostic":
            answers = payload.get("answers")
            if not isinstance(answers, list) or not all(isinstance(answer, str) for answer in answers):
                raise StateError("Submit an answer to every diagnostic question.")
            return self.jobs.start(lambda: self.study.run_diagnostic(answers))
        if action == "homework":
            submission = payload.get("submission")
            if not isinstance(submission, str):
                raise StateError("Homework must be provided as text.")
            return self.jobs.start(lambda: self.study.grade_homework(submission))
        if action == "updates":
            return self.jobs.start(self._check_updates)
        raise StateError("Unknown operation.")

    def _prepare_lesson(self, mode: str, payload: dict[str, Any]) -> dict[str, Any]:
        profile, session, lesson = self.study.prepare_lesson(
            mode,
            furigana=bool(payload.get("furigana", True)),
            romaji=bool(payload.get("romaji", True)),
        )
        lesson_id = secrets.token_urlsafe(18)
        with self._lessons_lock:
            self._lessons[lesson_id] = {
                "mode": mode,
                "profile": profile,
                "session": session,
                "lesson": lesson,
            }
        result: dict[str, Any] = {
            "lesson_id": lesson_id,
            "mode": mode,
            "title": lesson.get("title", session["topic"]),
            "questions": lesson["questions"],
        }
        if mode == "reading":
            result["passage"] = lesson["passage"]
            result["teaching_notes"] = lesson.get("teaching_notes", "")
            result["glossary"] = lesson.get("glossary", [])
        return result

    def _lesson_id(self, payload: dict[str, Any]) -> str:
        lesson_id = payload.get("lesson_id")
        if not isinstance(lesson_id, str):
            raise StateError("The lesson has expired. Please generate it again.")
        with self._lessons_lock:
            if lesson_id not in self._lessons:
                raise StateError("The lesson has expired. Please generate it again.")
        return lesson_id

    def _play_lesson(self, lesson_id: str) -> dict[str, bool]:
        lesson = self._get_lesson(lesson_id)
        self.study.play_listening(lesson["profile"], lesson["lesson"])
        return {"played": True}

    def _grade_lesson(self, lesson_id: str, answers: list[str]) -> dict[str, str]:
        lesson = self._get_lesson(lesson_id)
        expected = lesson["lesson"]["questions"]
        if len(answers) != len(expected):
            raise StateError(f"Answer all {len(expected)} questions before submitting.")
        if any(not answer.strip() for answer in answers):
            raise StateError("Please answer every question before submitting.")
        if lesson["mode"] == "reading":
            feedback = self.study.grade_reading(
                lesson["session"],
                lesson["lesson"]["passage"],
                expected,
                answers,
            )
        else:
            feedback = self.study.grade_listening(lesson["session"], lesson["lesson"], answers)
        with self._lessons_lock:
            self._lessons.pop(lesson_id, None)
        return {"feedback": feedback}

    def _get_lesson(self, lesson_id: str) -> dict[str, Any]:
        with self._lessons_lock:
            lesson = self._lessons.get(lesson_id)
        if lesson is None:
            raise StateError("The lesson has expired. Please generate it again.")
        return lesson

    def _speaking_practice(self) -> dict[str, str]:
        _, session = self.state.load_active_session()
        transcript, feedback = self.study.speaking_practice(session)
        return {"transcription": transcript, "feedback": feedback}

    def _check_updates(self) -> dict[str, Any] | None:
        profile = self.state.try_load_active_profile()
        if profile is None:
            return None
        result = UpdateChecker(self.state).check(profile)
        return asdict(result) if result else None

    def history(self, query: dict[str, list[str]]) -> dict[str, Any]:
        profile = self.state.try_load_active_profile()
        if profile is None:
            raise StateError("Select a language profile first.")
        try:
            week = int(query.get("week", [""])[0])
            session = int(query.get("session", [""])[0])
        except ValueError as exc:
            raise StateError("Choose a valid class.") from exc
        if week < 1 or session not in {1, 2}:
            raise StateError("Choose a valid class.")
        path = (
            self.state.data_dir
            / profile.language
            / "history"
            / f"week_{week:02}_session_{session:02}.json"
        )
        if not path.exists():
            return {}
        return json.loads(path.read_text(encoding="utf-8"))

    def handle_post(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        if path == "/api/profile/create":
            profile = self.state.create_profile(
                language=str(payload.get("language", "")),
                track_type=str(payload.get("track_type", "")),
                current_cefr=payload.get("current_cefr"),
                hf_repo_id=payload.get("hf_repo_id") or None,
                hf_file=payload.get("hf_file") or None,
            )
            return {"profile": asdict(profile)}
        if path == "/api/profile/switch":
            language = payload.get("language")
            if not isinstance(language, str):
                raise StateError("Choose a language profile.")
            self.state.switch_profile(language)
            return {"active_language": language}
        if path == "/api/settings":
            return self._save_settings(payload)
        if path == "/api/jobs":
            return {"job_id": self.create_job(payload)}
        raise StateError("Unknown action.")

    def _save_settings(self, payload: dict[str, Any]) -> dict[str, Any]:
        backend = payload.get("backend_mode")
        if backend not in {"local", "gemini", "hybrid"}:
            raise StateError("Choose local, Gemini, or hybrid mode.")
        api_key = payload.get("gemini_api_key")
        if isinstance(api_key, str) and api_key.strip():
            self.state.set_gemini_api_key(api_key.strip())
        config = self.state.config
        for key in ("local_base_url", "local_model", "gemini_model", "whisper_cpp_path", "whisper_model_path"):
            value = payload.get(key)
            if key == "local_model":
                if isinstance(value, str) and value.strip() and self.state.active_language:
                    self.state.set_profile_local_model(value)
                continue
            if isinstance(value, str) and value.strip():
                config[key] = value.strip()
        try:
            seconds = int(payload.get("recording_seconds", config["recording_seconds"]))
        except (TypeError, ValueError) as exc:
            raise StateError("Recording duration must be a number.") from exc
        if not 1 <= seconds <= 300:
            raise StateError("Recording duration must be between 1 and 300 seconds.")
        config["recording_seconds"] = seconds
        config["backend_mode"] = backend
        self.state.save_config(config)
        self.state.set_backend_mode(backend)
        self.llm.refresh_gemini_discovery()
        return {"saved": True}


class RequestHandler(BaseHTTPRequestHandler):
    application: AcademyApplication
    token: str

    def do_GET(self) -> None:
        if not self._authorized_host():
            self._send_json({"error": "Local browser access only."}, status=403)
            return
        parsed = urlparse(self.path)
        if parsed.path != "/" and not secrets.compare_digest(
            self.headers.get("X-Polyglot-Token", ""),
            self.token,
        ):
            self._send_json({"error": "Invalid session token."}, status=403)
            return
        try:
            if parsed.path == "/":
                self._send_html()
            elif parsed.path == "/api/state":
                self._send_json(self.application.snapshot())
            elif parsed.path.startswith("/api/jobs/"):
                job_id = parsed.path.removeprefix("/api/jobs/")
                self._send_json(self.application.jobs.get(job_id))
            elif parsed.path == "/api/history":
                self._send_json(self.application.history(parse_qs(parsed.query)))
            else:
                self._send_json({"error": "Not found."}, status=404)
        except (StateError, OSError, ValueError, json.JSONDecodeError) as exc:
            self._send_json({"error": str(exc)}, status=400)

    def do_POST(self) -> None:
        if not self._authorized_host() or not self._authorized_origin():
            self._send_json({"error": "Local browser access only."}, status=403)
            return
        if not secrets.compare_digest(self.headers.get("X-Polyglot-Token", ""), self.token):
            self._send_json({"error": "Invalid session token."}, status=403)
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            length = 0
        if length < 0 or length > MAX_REQUEST_BYTES:
            self._send_json({"error": "Request is too large."}, status=413)
            return
        if self.headers.get("Content-Type", "").split(";", 1)[0] != "application/json":
            self._send_json({"error": "Requests must use application/json."}, status=415)
            return
        try:
            payload = json.loads(self.rfile.read(length) or b"{}")
            if not isinstance(payload, dict):
                raise StateError("Request body must be a JSON object.")
            result = self.application.handle_post(urlparse(self.path).path, payload)
            self._send_json(result, status=202 if urlparse(self.path).path == "/api/jobs" else 200)
        except (StateError, OSError, ValueError, json.JSONDecodeError) as exc:
            self._send_json({"error": str(exc)}, status=400)

    def _authorized_host(self) -> bool:
        expected = f"127.0.0.1:{self.server.server_port}"
        return self.headers.get("Host", "") == expected

    def _authorized_origin(self) -> bool:
        origin = self.headers.get("Origin")
        return origin is None or origin == f"http://127.0.0.1:{self.server.server_port}"

    def _send_html(self) -> None:
        content = (WEB_DIR / "index.html").read_text(encoding="utf-8")
        content = content.replace("__POLYGLOT_TOKEN__", self.token)
        body = content.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self._security_headers()
        self.end_headers()
        self.wfile.write(body)

    def _send_json(self, payload: Any, *, status: int = 200) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self._security_headers()
        self.end_headers()
        self.wfile.write(body)

    def _security_headers(self) -> None:
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self' 'unsafe-inline'; "
            "style-src 'self' 'unsafe-inline'; connect-src 'self'; "
            "object-src 'none'; base-uri 'none'; frame-ancestors 'none'",
        )

    def log_message(self, _format: str, *_args: Any) -> None:
        _ = (_format, _args)


def run_app() -> None:
    application = AcademyApplication()
    application.state.ensure_config()
    token = secrets.token_urlsafe(32)
    handler = type(
        "PolyglotRequestHandler",
        (RequestHandler,),
        {"application": application, "token": token},
    )
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    server.daemon_threads = True
    url = f"http://127.0.0.1:{server.server_port}/"
    print(f"Polyglot Academy is running at {url}")
    print("Leave this terminal open while you study. Press Ctrl+C to stop.")
    webbrowser.open(url, new=2)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nPolyglot Academy stopped.")
    finally:
        server.server_close()
