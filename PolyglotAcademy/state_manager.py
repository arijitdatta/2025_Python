from __future__ import annotations

import json
import os
import re
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any


class StateError(Exception):
    """Raised when persisted school state is invalid or a transition is disallowed."""


def is_german_language(language: str) -> bool:
    return language.strip().casefold() in {"german", "de", "deutsch"}


@dataclass
class Profile:
    language: str
    track_type: str
    current_cefr: str
    active_backend: str = "local"
    hf_repo_id: str | None = None
    hf_file: str | None = None
    local_model: str = ""


REFRESHER_TOPICS = [
    "Konjunktiv I: indirect speech and reported claims",
    "Konjunktiv II: counterfactuals and diplomatic requests",
    "Nominalisierung and precise academic prose",
    "Idioms, collocations, and phraseological nuance",
    "Register shifts: formal, neutral, and colloquial",
    "Stylistic editing: concision, emphasis, and rhythm",
    "Complex syntax and information structure",
    "C1/C2 argumentation and evidence",
]

ZERO_TOPICS = {
    "Italian": [
        ("A1", "Alphabet, pronunciation, greetings, and classroom phrases"),
        ("A1", "Articles, gender, and singular/plural nouns"),
        ("A1", "Present tense of essere, avere, and regular verbs"),
        ("A2", "Daily routines, time, and common irregular verbs"),
        ("A2", "Past events with passato prossimo"),
        ("B1", "Opinions, plans, and connected narration"),
        ("B1", "Imperfetto versus passato prossimo"),
        ("B2", "Subjunctive mood and complex clauses"),
        ("B2", "Argumentation, idioms, and register"),
        ("C1", "Academic and professional communication"),
        ("C1", "Stylistic variation and extended discourse"),
        ("C2", "Literary nuance, rhetoric, and idiomatic mastery"),
    ],
    "Japanese": [
        ("A1", "Japanese sounds, mora timing, and greetings"),
        ("A1", "Hiragana: vowels, k/s/t/n rows"),
        ("A1", "Hiragana: remaining rows, small kana, and dakuten"),
        ("A1", "Katakana and loanword pronunciation"),
        ("A1", "Basic particles は, の, か and simple sentences"),
        ("A1", "Numbers, time, and polite です/ます verbs"),
        ("A2", "Everyday verbs, particles を/に/で, and requests"),
        ("A2", "Adjectives, past tense, and daily-life dialogues"),
        ("B1", "Plain forms, reasons, and connected narration"),
        ("B1", "Kanji foundations and practical reading"),
        ("B2", "Nuance, conditionals, and casual/formal register"),
        ("B2", "Long-form listening and written argument"),
        ("C1", "Honorific language and professional communication"),
        ("C1", "Abstract reading and stylistic nuance"),
        ("C2", "Literary texts, rhetoric, and advanced register"),
    ],
}

GERMAN_DIAGNOSTIC = [
    "Formuliere die Aussage in indirekter Rede: Der Minister sagt: „Wir prüfen den Vorschlag erneut.“",
    "Ergänze passend: Wenn die Regierung früher reagiert ___, wäre die Lage weniger angespannt.",
    "Nominalisiere: Obwohl die Nachfrage deutlich sank, blieb die Produktion stabil.",
    "Erkläre die Bedeutung von „ins Gewicht fallen“ und bilde einen passenden Satz.",
    "Formuliere die Bitte in einem angemessen höflichen, formellen Register: „Schicken Sie mir die Unterlagen heute.“",
    "Unterscheide stilistisch: „Das ist nicht ganz unproblematisch“ und „Das ist problematisch“.",
    "Korrigiere und begründe: „Er behauptete, er ist rechtzeitig angekommen.“",
    "Ersetze „machen“ in „eine Entscheidung machen“ durch die idiomatisch passende Verbindung.",
    "Formuliere den Satz prägnanter, ohne die Einschränkung zu verlieren: „Es kann nicht ausgeschlossen werden, dass …“",
    "Bilde eine irreale Bedingung zur Vergangenheit: Ich habe den Hinweis übersehen; deshalb machte ich den Fehler.",
    "Welche Wirkung hat der Wechsel vom Passiv zum Aktiv in einem wissenschaftlichen Text? Gib ein Beispiel.",
    "Wähle die passendere Wendung für einen formellen Bericht und begründe: „Kinder kriegen“ / „Kinder bekommen“ / „Kinder haben“.",
    "Setze in indirekte Rede: Die Zeugin erklärte: „Ich habe den Wagen nicht gesehen.“",
    "Erkläre die Bedeutungsnuance von „wohl“, „vermutlich“ und „angeblich“.",
    "Überarbeite diesen Satz für einen differenzierten C2-Kommentar: „Die Idee ist gut, aber sie hat auch Probleme.“",
]


class StateManager:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.data_dir = root / "data"
        self.config_path = root / "config.json"
        self.active_path = self.data_dir / "active_profile.json"

    def ensure_config(self) -> dict[str, Any]:
        default = {
            "local_base_url": "http://localhost:8080/v1",
            "local_model": "local-model",
            "backend_mode": "local",
            "request_timeout_seconds": 120,
            "gemini_model": "gemini-2.5-flash",
            "whisper_cpp_path": "./whisper.cpp/build/bin/whisper-cli",
            "whisper_model_path": "./whisper.cpp/models/ggml-base.bin",
            "recording_seconds": 15,
            "local_model_path": "",
            "local_model_sha256": "",
            "local_model_last_modified": "",
            "last_known_remote_revision": "",
        }
        if not self.config_path.exists():
            self._write_json(self.config_path, default)
            return default
        try:
            config = json.loads(self.config_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise StateError(f"Invalid JSON in {self.config_path}: {exc}") from exc
        return {**default, **config}

    @property
    def config(self) -> dict[str, Any]:
        return self.ensure_config()

    def save_config(self, config: dict[str, Any]) -> None:
        self._write_json(self.config_path, config)

    def set_gemini_api_key(self, api_key: str) -> None:
        env_path = self.root / ".env"
        lines = env_path.read_text(encoding="utf-8").splitlines() if env_path.exists() else []
        replaced = False
        updated = []
        for line in lines:
            if line.strip().startswith("GEMINI_API_KEY="):
                updated.append(f"GEMINI_API_KEY={api_key}")
                replaced = True
            else:
                updated.append(line)
        if not replaced:
            updated.append(f"GEMINI_API_KEY={api_key}")
        env_path.write_text("\n".join(updated).rstrip() + "\n", encoding="utf-8")
        env_path.chmod(0o600)
        os.environ["GEMINI_API_KEY"] = api_key

    @property
    def active_language(self) -> str | None:
        if not self.active_path.exists():
            return None
        try:
            return json.loads(self.active_path.read_text(encoding="utf-8")).get("language")
        except json.JSONDecodeError as exc:
            raise StateError(f"Invalid active profile state: {exc}") from exc

    def list_profiles(self) -> list[Profile]:
        profiles: list[Profile] = []
        if not self.data_dir.exists():
            return profiles
        for path in sorted(self.data_dir.glob("*/profile.json")):
            profiles.append(self._load_profile(path.parent.name))
        return profiles

    def try_load_active_profile(self) -> Profile | None:
        if not self.active_language:
            return None
        return self._load_profile()

    def create_profile(
        self,
        language: str,
        track_type: str,
        current_cefr: str | None = None,
        hf_repo_id: str | None = None,
        hf_file: str | None = None,
    ) -> Profile:
        language = language.strip()
        if not language or not re.fullmatch(r"[\w -]+", language, flags=re.UNICODE):
            raise StateError("Language name must contain only letters, numbers, spaces, _ or -.")
        if track_type not in {"refresher", "zero_to_hero"}:
            raise StateError("Track must be refresher or zero_to_hero.")
        directory = self._language_dir(language)
        if (directory / "profile.json").exists():
            raise StateError(f"Profile already exists: {language}")
        if track_type == "refresher":
            level = current_cefr or "C2"
        else:
            level = current_cefr or "A1"
        if level not in {"A1", "A2", "B1", "B2", "C1", "C2"}:
            raise StateError("CEFR level must be one of A1, A2, B1, B2, C1, C2.")
        backend_mode = self.config.get("backend_mode", "local")
        selected_backend = backend_mode if backend_mode in {"local", "gemini"} else "local"
        profile = Profile(
            language,
            track_type,
            level,
            selected_backend,
            hf_repo_id,
            hf_file,
            str(self.config.get("local_model", "local-model")),
        )
        directory.mkdir(parents=True, exist_ok=True)
        self._write_json(directory / "profile.json", asdict(profile))
        self._write_json(directory / "mistake_ledger.json", {"mistakes": []})
        syllabus = self._build_syllabus(profile)
        self._write_json(directory / "syllabus.json", syllabus)
        self._write_json(self.active_path, {"language": language})
        return profile

    def switch_profile(self, language: str) -> None:
        if not (self._language_dir(language) / "profile.json").exists():
            raise StateError(f"No profile found for {language}.")
        self._write_json(self.active_path, {"language": language})

    def _build_syllabus(self, profile: Profile) -> dict[str, Any]:
        topics: list[tuple[str, str]]
        if profile.track_type == "refresher":
            topics = [("C2", topic) for topic in REFRESHER_TOPICS]
        else:
            topics = ZERO_TOPICS.get(profile.language.title(), self._generic_topics())
        sessions = []
        for index, (level, topic) in enumerate(topics):
            sessions.append(
                {
                    "week": index // 2 + 1,
                    "session": index % 2 + 1,
                    "topic": topic,
                    "status": "active" if index == 0 else "locked",
                    "cefr_target": level,
                    "classwork_objectives": [
                        f"Understand and practice {topic.lower()}",
                        "Produce accurate target-language examples",
                    ],
                    "homework_assignment": f"Complete a short written task demonstrating {topic.lower()}.",
                }
            )
        return {
            "sessions_per_week": 2,
            "sessions": sessions,
            "planning_notice": (
                "Week and session labels are planning markers, not completion estimates. "
                "CEFR progression, especially C1/C2, varies greatly and requires sustained study."
            ),
        }

    @staticmethod
    def _generic_topics() -> list[tuple[str, str]]:
        return [
            ("A1", "Sound system, greetings, and essential phrases"),
            ("A1", "Basic grammar, vocabulary, and everyday exchanges"),
            ("A2", "Daily routines, time, and practical conversations"),
            ("A2", "Past and future events in familiar contexts"),
            ("B1", "Connected narration and expressing opinions"),
            ("B1", "Reading, listening, and extended conversation"),
            ("B2", "Complex grammar and nuanced argument"),
            ("B2", "Formal register and authentic media"),
            ("C1", "Advanced comprehension and academic language"),
            ("C1", "Professional communication and stylistic control"),
            ("C2", "Literary nuance, idioms, and rhetoric"),
            ("C2", "Flexible mastery across registers and contexts"),
        ]

    def _language_dir(self, language: str | None = None) -> Path:
        name = language or self.active_language
        if not name:
            raise StateError("No active language profile. Create one first.")
        if not re.fullmatch(r"[\w -]+", name, flags=re.UNICODE):
            raise StateError("Invalid language profile name.")
        return self.data_dir / name

    def _load_profile(self, language: str | None = None) -> Profile:
        path = self._language_dir(language) / "profile.json"
        try:
            return Profile(**json.loads(path.read_text(encoding="utf-8")))
        except FileNotFoundError as exc:
            raise StateError(f"Profile file not found: {path}") from exc
        except (json.JSONDecodeError, TypeError) as exc:
            raise StateError(f"Invalid profile at {path}: {exc}") from exc

    def load_active(self) -> tuple[Profile, dict[str, Any]]:
        profile = self._load_profile()
        try:
            syllabus = json.loads((self._language_dir() / "syllabus.json").read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise StateError(f"Could not load syllabus: {exc}") from exc
        return profile, syllabus

    def load_active_session(self) -> tuple[Profile, dict[str, Any]]:
        profile, syllabus = self.load_active()
        active = [item for item in syllabus["sessions"] if item.get("status") == "active"]
        if len(active) != 1:
            raise StateError("Syllabus must contain exactly one active session.")
        return profile, active[0]

    def _load_ledger(self) -> dict[str, Any]:
        path = self._language_dir() / "mistake_ledger.json"
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise StateError(f"Could not load mistake ledger: {exc}") from exc

    def prompt_state(self) -> dict[str, Any]:
        profile, syllabus = self.load_active()
        active = [session for session in syllabus["sessions"] if session.get("status") == "active"]
        if len(active) != 1:
            raise StateError("LLM calls require exactly one active syllabus session.")
        ledger = self._load_ledger()
        mistakes = sorted(
            ledger.get("mistakes", []),
            key=lambda item: (-int(item.get("frequency", 0)), item.get("error_type", "")),
        )[:8]
        return {
            "profile": asdict(profile),
            "active_session": active[0],
            "top_recurring_mistakes": mistakes,
        }

    @staticmethod
    def diagnostic_questions() -> list[str]:
        return GERMAN_DIAGNOSTIC.copy()

    def save_diagnostic(self, result: dict[str, Any]) -> None:
        directory = self._language_dir()
        self._write_json(directory / "diagnostic.json", result)
        profile, syllabus = self.load_active()
        if profile.track_type != "refresher":
            raise StateError("Diagnostic results can only customize a refresher syllabus.")
        assessed_level = result.get("overall_cefr")
        if assessed_level in {"C1", "C2"}:
            profile.current_cefr = assessed_level
            self._write_json(directory / "profile.json", asdict(profile))
        rusty_areas = result.get("rusty_areas", [])
        if not isinstance(rusty_areas, list):
            raise StateError("Diagnostic rusty_areas must be a JSON array.")
        topics = [str(area).strip() for area in rusty_areas if str(area).strip()]
        if topics:
            sessions = syllabus["sessions"]
            for index, area in enumerate(topics[: len(sessions)]):
                session = sessions[index]
                session["topic"] = f"Diagnostic focus: {area}"
                session["classwork_objectives"] = [
                    f"Restore C1/C2 accuracy in {area}",
                    "Apply the skill in a nuanced, level-appropriate context",
                ]
                session["homework_assignment"] = (
                    f"Write a short C2-level response demonstrating accurate use of {area}."
                )
            self._write_json(directory / "syllabus.json", syllabus)

    def complete_active_session(
        self,
        session: dict[str, Any],
        grade: dict[str, Any],
        submission: str,
    ) -> None:
        profile, syllabus = self.load_active()
        current = next(
            (
                item
                for item in syllabus["sessions"]
                if item.get("week") == session.get("week")
                and item.get("session") == session.get("session")
            ),
            None,
        )
        if current is None or current.get("status") != "active":
            raise StateError("Cannot grade homework for a session that is not active.")
        current["status"] = "completed"
        next_session = next(
            (item for item in syllabus["sessions"] if item.get("status") == "locked"),
            None,
        )
        if next_session:
            next_session["status"] = "active"
            profile.current_cefr = next_session.get("cefr_target", profile.current_cefr)
        directory = self._language_dir()
        history = directory / "history" / f"week_{current['week']:02}_session_{current['session']:02}.json"
        previous = self._load_history(history)
        self._write_json(
            history,
            {
                "week": current["week"],
                "session": current["session"],
                "topic": current["topic"],
                "completed_classwork": previous.get("completed_classwork", []),
                "homework_submission": submission,
                "grading_feedback": grade,
                "action_steps": grade.get("action_steps", []),
            },
        )
        self._update_ledger(grade.get("errors", []))
        self._write_json(directory / "profile.json", asdict(profile))
        self._write_json(directory / "syllabus.json", syllabus)

    def record_classwork(
        self,
        session: dict[str, Any],
        mode: str,
        details: dict[str, Any],
    ) -> None:
        _, active = self.load_active_session()
        if (active.get("week"), active.get("session")) != (
            session.get("week"),
            session.get("session"),
        ):
            raise StateError("Cannot record classwork for a session that is not active.")
        history = (
            self._language_dir()
            / "history"
            / f"week_{session['week']:02}_session_{session['session']:02}.json"
        )
        data = self._load_history(history)
        data.update(
            {
                "week": session["week"],
                "session": session["session"],
                "topic": session["topic"],
            }
        )
        data.setdefault("completed_classwork", []).append({"mode": mode, **details})
        self._write_json(history, data)

    @staticmethod
    def _load_history(path: Path) -> dict[str, Any]:
        if not path.exists():
            return {}
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise StateError(f"Invalid session history at {path}: {exc}") from exc
        if not isinstance(data, dict):
            raise StateError(f"Session history must be a JSON object: {path}")
        return data

    def _update_ledger(self, errors: list[dict[str, Any]]) -> None:
        ledger = self._load_ledger()
        entries = ledger.setdefault("mistakes", [])
        for error in errors:
            error_type = str(error.get("error_type", "other"))
            excerpt = str(error.get("excerpt", "")).strip()
            key = (error_type.casefold(), excerpt.casefold())
            existing = next(
                (
                    item
                    for item in entries
                    if (str(item.get("error_type", "")).casefold(), str(item.get("example", "")).casefold()) == key
                ),
                None,
            )
            if existing:
                existing["frequency"] = int(existing.get("frequency", 0)) + 1
                existing["remediation_drills"] = list(
                    dict.fromkeys(
                        list(existing.get("remediation_drills", []))
                        + list(error.get("remediation_drills", []))
                    )
                )
            else:
                entries.append(
                    {
                        "error_type": error_type,
                        "example": excerpt,
                        "explanation": str(error.get("explanation", "")),
                        "frequency": 1,
                        "remediation_drills": error.get("remediation_drills", []),
                    }
                )
        entries.sort(key=lambda item: (-int(item.get("frequency", 0)), item.get("error_type", "")))
        self._write_json(self._language_dir() / "mistake_ledger.json", ledger)

    def set_backend_mode(self, mode: str) -> None:
        if mode not in {"local", "gemini", "hybrid"}:
            raise StateError("Backend mode must be local, gemini, or hybrid.")
        config = self.config
        config["backend_mode"] = mode
        self.save_config(config)
        if mode in {"local", "gemini"} and self.active_language:
            profile = self._load_profile()
            profile.active_backend = mode
            self._write_json(self._language_dir() / "profile.json", asdict(profile))

    def set_profile_local_model(self, model: str) -> None:
        model = model.strip()
        if not model:
            raise StateError("Local model name cannot be empty.")
        profile = self._load_profile()
        profile.local_model = model
        self._write_json(self._language_dir() / "profile.json", asdict(profile))

    @staticmethod
    def _write_json(path: Path, payload: Any) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        content = json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
        descriptor, temporary_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8") as file:
                file.write(content)
                file.flush()
                os.fsync(file.fileno())
            os.replace(temporary_name, path)
        except Exception:
            if os.path.exists(temporary_name):
                os.unlink(temporary_name)
            raise
