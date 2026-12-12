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
                return json.loads(result)
            except json.JSONDecodeError as exc:
                raise LLMError(f"Model returned invalid JSON: {exc}") from exc
        return result if isinstance(result, str) else json.dumps(result, ensure_ascii=False)

    @staticmethod
    def _call_backend(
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
                generation_config: dict[str, Any] = {
                    "system_instruction": system_prompt,
                    "temperature": 0.35,
                }
                if json_mode:
                    generation_config["response_mime_type"] = "application/json"
                response = client.models.generate_content(
                    model=config["gemini_model"],
                    contents=json.dumps(user_content, ensure_ascii=False),
                    config=types.GenerateContentConfig(**generation_config),
                )
                if response.text is None:
                    raise LLMError("Gemini returned an empty response.")
                return response.text
            except ImportError as exc:
                raise LLMError("Install google-genai to use the Gemini backend.") from exc
            except LLMError:
                raise
            except Exception as exc:
                raise LLMError(f"Gemini request failed: {exc}") from exc
        raise LLMError(f"Unsupported backend: {backend}")
