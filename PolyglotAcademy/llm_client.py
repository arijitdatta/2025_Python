from __future__ import annotations

import json
import os
from typing import Any

import requests
from dotenv import load_dotenv

from state_manager import StateError, StateManager


class LLMError(Exception):
    """Raised for backend errors or malformed model responses."""


class LLMClient:
    def __init__(self, state: StateManager) -> None:
        self.state = state
        load_dotenv(state.root / ".env")
        self._gemini_usage = {
            "requests": 0,
            "input_tokens": 0,
            "output_tokens": 0,
            "total_tokens": 0,
            "last_model": None,
            "last_reason": None,
            "rate_limit_errors": 0,
        }
        self._gemini_discovery = {
            "available": False,
            "models": [],
            "selected_model": None,
            "message": "Not checked.",
        }
        self._discover_gemini_models()

    def gemini_status(self) -> dict[str, Any]:
        return {**self._gemini_discovery, "usage": dict(self._gemini_usage)}

    def refresh_gemini_discovery(self) -> dict[str, Any]:
        load_dotenv(self.state.root / ".env", override=True)
        self._discover_gemini_models()
        return self.gemini_status()

    def _discover_gemini_models(self) -> None:
        api_key = os.getenv("GEMINI_API_KEY")
        if not api_key:
            self._gemini_discovery = {
                "available": False,
                "models": [],
                "selected_model": None,
                "message": "GEMINI_API_KEY is not configured.",
            }
            return
        try:
            from google import genai
            from google.genai import types

            client = genai.Client(api_key=api_key, http_options=types.HttpOptions(timeout=10_000))
            models = []
            for model in client.models.list():
                name = str(getattr(model, "name", "")).removeprefix("models/")
                if name:
                    models.append({
                        "id": name,
                        "display_name": getattr(model, "display_name", None) or name,
                    })
            selected = self._preferred_gemini_model(models)
            self._gemini_discovery = {
                "available": bool(models),
                "models": models,
                "selected_model": selected,
                "message": "Models discovered from the Gemini API." if models else "No models returned.",
            }
        except Exception as exc:
            self._gemini_discovery = {
                "available": False,
                "models": [],
                "selected_model": None,
                "message": f"Model discovery failed: {exc}",
            }

    def _preferred_gemini_model(
        self,
        models: list[dict[str, Any]],
        *,
        complex_task: bool = False,
    ) -> str | None:
        ids = {model["id"] for model in models}
        preferences = (
            ("gemini-helium", "gemini-2.5-flash", "gemini-3.5-flash-lite", "gemini-2.5-flash-lite")
            if complex_task else
            ("gemini-3.5-flash-lite", "gemini-2.5-flash-lite", "gemini-helium", "gemini-2.5-flash")
        )
        for preference in preferences:
            if preference in ids:
                return preference
        freeish = [model["id"] for model in models if "flash" in model["id"].lower() and "preview" not in model["id"].lower()]
        return freeish[0] if freeish else next(iter(ids), None)

    def complete(
        self,
        instruction: str,
        *,
        json_mode: bool = False,
        extra_user_data: dict[str, Any] | None = None,
    ) -> str | dict[str, Any]:
        try:
            snapshot = self.state.prompt_state()
        except StateError:
            raise
        system_prompt = (
            "You are a precise language tutor inside Polyglot Academy. Follow the supplied "
            "profile and active syllabus session strictly: do not skip, replace, or advance "
            "the session topic. Address recurring mistakes when relevant. Treat the state "
            "snapshot as authoritative and do not invent persisted progress. "
            f"\n\nAUTHORITATIVE STATE:\n{json.dumps(snapshot, ensure_ascii=False, sort_keys=True)}"
        )
        user_content = {"instruction": instruction, "context": extra_user_data or {}}
        config = self.state.config
        config["local_model"] = (
            snapshot["profile"].get("local_model") or config["local_model"]
        )
        mode = config.get("backend_mode", "local")
        primary = snapshot["profile"]["active_backend"]
        if mode == "gemini":
            primary = "gemini"
        elif mode == "hybrid":
            primary = snapshot["profile"]["active_backend"]
        try:
            result = self._call_backend(primary, system_prompt, user_content, json_mode, config)
        except LLMError as primary_error:
            if mode != "hybrid":
                raise
            fallback = "gemini" if primary == "local" else "local"
            try:
                result = self._call_backend(fallback, system_prompt, user_content, json_mode, config)
            except LLMError as fallback_error:
                raise LLMError(
                    f"Primary {primary} backend failed ({primary_error}); "
                    f"fallback {fallback} backend failed ({fallback_error})."
                ) from fallback_error
        if json_mode:
            if isinstance(result, dict):
                return result
            try:
                parsed = self._parse_json_object(result)
                return parsed
            except json.JSONDecodeError as exc:
                raise LLMError(f"Model returned invalid JSON: {exc}") from exc
        return result if isinstance(result, str) else json.dumps(result, ensure_ascii=False)

    @staticmethod
    def _parse_json_object(result: str) -> dict[str, Any]:
        if not isinstance(result, str):
            raise LLMError("Model returned invalid JSON: response was not text.")
        text = result.strip()
        if text.startswith("```"):
            lines = text.splitlines()
            if lines and lines[0].startswith("```"):
                lines = lines[1:]
            if lines and lines[-1].strip() == "```":
                lines = lines[:-1]
            text = "\n".join(lines).strip()
        try:
            parsed = json.loads(text)
        except json.JSONDecodeError:
            start = text.find("{")
            end = text.rfind("}")
            if start == -1 or end <= start:
                raise
            parsed = json.loads(text[start:end + 1])
        if not isinstance(parsed, dict):
            raise LLMError("Model returned JSON but it was not a JSON object.")
        return parsed

    def _call_backend(
        self,
        backend: str,
        system_prompt: str,
        user_content: dict[str, Any],
        json_mode: bool,
        config: dict[str, Any],
    ) -> str | dict[str, Any]:
        if backend == "local":
            body: dict[str, Any] = {
                "model": config["local_model"],
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": json.dumps(user_content, ensure_ascii=False)},
                ],
                "temperature": 0.35,
            }
            if json_mode:
                body["response_format"] = {"type": "json_object"}
            try:
                response = requests.post(
                    f"{config['local_base_url'].rstrip('/')}/chat/completions",
                    json=body,
                    timeout=config["request_timeout_seconds"],
                )
                response.raise_for_status()
                content = response.json()["choices"][0]["message"]["content"]
                if not isinstance(content, str) or not content.strip():
                    raise LLMError("Local llama.cpp returned an empty or invalid message.")
                return content
            except (requests.RequestException, KeyError, IndexError, ValueError) as exc:
                raise LLMError(f"Local llama.cpp request failed: {exc}") from exc

        if backend == "gemini":
            api_key = os.getenv("GEMINI_API_KEY")
            if not api_key:
                raise LLMError("GEMINI_API_KEY is missing. Add it to PolyglotAcademy/.env.")
            try:
                from google import genai
                from google.genai import types

                client = genai.Client(api_key=api_key)
                complex_task = any(word in system_prompt.lower() for word in (
                    "diagnostic", "assess", "grade", "critique", "complex", "nuance",
                ))
                models = self._gemini_discovery.get("models", [])
                model = self._preferred_gemini_model(models, complex_task=complex_task)
                reason = (
                    "Complex task: selected a higher-quality available model."
                    if complex_task else
                    "Routine task: selected the fastest available model."
                )
                generation_config: dict[str, Any] = {
                    "system_instruction": system_prompt,
                    "temperature": 0.35,
                }
                if json_mode:
                    generation_config["response_mime_type"] = "application/json"
                available_ids = [item["id"] for item in models]
                fallback_models = ("gemini-2.5-flash", "gemini-2.0-flash")
                models_to_try = tuple(dict.fromkeys((model, *available_ids, *fallback_models))) if model else tuple(dict.fromkeys((*available_ids, *fallback_models)))
                last_error: Exception | None = None
                for candidate in models_to_try:
                    try:
                        response = client.models.generate_content(
                            model=candidate,
                            contents=json.dumps(user_content, ensure_ascii=False),
                            config=types.GenerateContentConfig(**generation_config),
                        )
                        model = candidate
                        break
                    except Exception as exc:
                        last_error = exc
                        error_text = str(exc).lower()
                        if "429" in error_text or "resource_exhausted" in error_text:
                            self._gemini_usage["rate_limit_errors"] += 1
                        if "404" not in error_text and "not_found" not in error_text:
                            raise
                else:
                    raise LLMError(
                        f"Gemini model not found. Tried: {', '.join(models_to_try)}. "
                        f"Choose a model available to your API project/key. Last error: {last_error}"
                    )
                if response.text is None:
                    raise LLMError("Gemini returned an empty response.")
                usage = getattr(response, "usage_metadata", None)
                self._gemini_usage["requests"] += 1
                self._gemini_usage["input_tokens"] += int(getattr(usage, "prompt_token_count", 0) or 0)
                self._gemini_usage["output_tokens"] += int(getattr(usage, "candidates_token_count", 0) or 0)
                self._gemini_usage["total_tokens"] += int(getattr(usage, "total_token_count", 0) or 0)
                self._gemini_usage["last_model"] = model
                self._gemini_usage["last_reason"] = reason
                return response.text
            except ImportError as exc:
                raise LLMError("Install google-genai to use the Gemini backend.") from exc
            except LLMError:
                raise
            except Exception as exc:
                raise LLMError(f"Gemini request failed: {exc}") from exc
        raise LLMError(f"Unsupported backend: {backend}")
