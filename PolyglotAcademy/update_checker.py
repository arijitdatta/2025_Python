from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import requests

from state_manager import Profile, StateManager


@dataclass
class UpdateResult:
    update_available: bool
    offline: bool
    message: str


class UpdateChecker:
    API_URL = "https://huggingface.co/api/models/"

    def __init__(self, state: StateManager) -> None:
        self.state = state

    def check(self, profile: Profile) -> UpdateResult | None:
        if not profile.hf_repo_id:
            return None
        try:
            response = requests.get(
                f"{self.API_URL}{profile.hf_repo_id}",
                timeout=5,
                headers={"Accept": "application/json"},
            )
            response.raise_for_status()
            remote: dict[str, Any] = response.json()
        except (requests.RequestException, ValueError):
            return UpdateResult(False, True, "Hugging Face is unreachable; offline use is unaffected.")

        config = self.state.config
        remote_revision = str(remote.get("sha", ""))
        previous_revision = str(config.get("last_known_remote_revision", ""))
        siblings = remote.get("siblings") or []
        remote_files = {item.get("rfilename"): item for item in siblings if isinstance(item, dict)}
        selected_file = profile.hf_file
        if not selected_file:
            selected_file = next(
                (name for name in remote_files if isinstance(name, str) and name.lower().endswith(".gguf")),
                None,
            )
        file_meta = remote_files.get(selected_file, {}) if selected_file else {}
        lfs_meta = file_meta.get("lfs") or {}
        remote_sha = str(lfs_meta.get("oid", "")).removeprefix("sha256:")
        local_sha = str(config.get("local_model_sha256", "")).removeprefix("sha256:")
        remote_last_modified = str(remote.get("lastModified", ""))
        local_last_modified = str(config.get("local_model_last_modified", ""))
        timestamp_changed = bool(
            remote_last_modified
            and local_last_modified
            and "T" in remote_last_modified
            and "T" in local_last_modified
            and remote_last_modified > local_last_modified
        )
        updated = bool(
            (remote_revision and previous_revision and remote_revision != previous_revision)
            or (remote_sha and local_sha and remote_sha != local_sha)
            or timestamp_changed
        )
        config["last_known_remote_revision"] = remote_revision or previous_revision
        if remote_last_modified:
            config["local_model_last_modified"] = remote_last_modified
        self.state.save_config(config)
        if updated:
            return UpdateResult(
                True,
                False,
                f"{profile.hf_repo_id} has a newer revision or a changed GGUF file"
                + (f" ({selected_file})" if selected_file else "")
                + ".",
            )
        return UpdateResult(
            False,
            False,
            f"{profile.hf_repo_id} is up to date at revision {remote_revision or 'unknown'}.",
        )
