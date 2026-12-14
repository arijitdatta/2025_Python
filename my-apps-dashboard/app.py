#!/usr/bin/env python3
"""Local cockpit dashboard for starting and stopping development apps."""

from __future__ import annotations

import json
import os
import shlex
import signal
import subprocess
import threading
import time
import uuid
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse


ROOT = Path(__file__).resolve().parent
CONFIG_PATH = ROOT / "modules.json"
LLM_CONFIG_PATH = ROOT / "llm_module.json"
RUNTIME_PATH = ROOT / ".runtime"
HOST = "127.0.0.1"
PORT = int(os.environ.get("DASHBOARD_PORT", "8765"))
PENDING_STARTS: dict[str, float] = {}
LLM_LOCK = threading.RLock()
STOP_TIMEOUT_SECONDS = 120


def default_modules() -> list[dict[str, str]]:
    examples = [
        ("Spring Boot 01", "./mvnw spring-boot:run"),
        ("Spring Boot 02", "mvn spring-boot:run"),
        ("Python App 01", "python3 app.py"),
        ("Python App 02", "python3 app.py"),
        ("Python App 03", "python3 app.py"),
    ]
    return [
        {
            "id": uuid.uuid4().hex,
            "name": name,
            "path": "",
            "command": command,
        }
        for name, command in examples
    ]


def load_modules() -> list[dict[str, str]]:
    if not CONFIG_PATH.exists():
        modules = default_modules()
        save_modules(modules)
        return modules
    try:
        modules = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise RuntimeError(f"Could not read {CONFIG_PATH.name}: {error}") from error
    if not isinstance(modules, list):
        raise RuntimeError(f"{CONFIG_PATH.name} must contain a list of modules.")
    return modules


def save_modules(modules: list[dict[str, str]]) -> None:
    temporary_path = CONFIG_PATH.with_suffix(".tmp")
    temporary_path.write_text(
        json.dumps(modules, indent=2) + "\n", encoding="utf-8"
    )
    temporary_path.replace(CONFIG_PATH)


def _is_llm_command(command: str) -> bool:
    normalized = command.replace("\\\r\n", " ").replace("\\\n", " ")
    for line in normalized.splitlines():
        try:
            tokens = shlex.split(line, comments=True)
        except ValueError:
            continue
        while tokens and (tokens[0] == "exec" or tokens[0].startswith("PATH=")):
            tokens.pop(0)
        if tokens and tokens[0] == "env":
            tokens.pop(0)
            while tokens and "=" in tokens[0]:
                tokens.pop(0)
        if tokens and Path(tokens[0]).name == "llama-server":
            return True
    return False


def _validate_llm_module(payload: dict[str, object], existing: dict[str, object] | None = None) -> dict[str, object]:
    name = payload.get("name")
    models = payload.get("models")
    if not isinstance(name, str) or not name.strip():
        raise ValueError("Give the LLM module a name.")
    if not isinstance(models, list):
        raise ValueError("LLM models must be provided as a list.")
    if len(models) > 10:
        raise ValueError("An LLM module can contain at most 10 models.")

    validated: list[dict[str, str]] = []
    seen_ids: set[str] = set()
    for model in models:
        if not isinstance(model, dict):
            raise ValueError("Each LLM model must be an object.")
        values: dict[str, str] = {}
        for field in ("name", "path", "command"):
            value = model.get(field)
            if not isinstance(value, str):
                raise ValueError(f"Model {field} must be text.")
            values[field] = value.strip()
        values["command"] = values["command"].replace("\r\n", "\n").replace("\r", "\n")
        if not values["name"]:
            raise ValueError("Every LLM model needs a name.")
        if not values["command"]:
            raise ValueError(f"Enter a launch command for {values['name']}.")
        model_id = model.get("id")
        if not isinstance(model_id, str) or not model_id:
            model_id = uuid.uuid4().hex
        if model_id in seen_ids:
            raise ValueError("LLM model IDs must be unique.")
        seen_ids.add(model_id)
        validated.append({"id": model_id, **values})

    module_id = payload.get("id")
    if not isinstance(module_id, str) or not module_id:
        module_id = (existing or {}).get("id") or uuid.uuid4().hex
    return {"id": module_id, "name": name.strip(), "models": validated}


def load_llm_module() -> dict[str, object] | None:
    with LLM_LOCK:
        if LLM_CONFIG_PATH.exists():
            try:
                module = json.loads(LLM_CONFIG_PATH.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as error:
                raise RuntimeError(f"Could not read {LLM_CONFIG_PATH.name}: {error}") from error
            if not isinstance(module, dict) or not isinstance(module.get("models"), list):
                raise RuntimeError(f"{LLM_CONFIG_PATH.name} must contain an LLM module and model list.")
            try:
                return _validate_llm_module(module, module)
            except ValueError as error:
                raise RuntimeError(f"Invalid {LLM_CONFIG_PATH.name}: {error}") from error

        modules = load_modules()
        model_modules = [module for module in modules if _is_llm_command(module.get("command", ""))]
        if not model_modules:
            return None

        migrated = {
            "id": uuid.uuid4().hex,
            "name": "LLM Module",
            "models": [
                {
                    "id": module["id"],
                    "name": module["name"],
                    "path": module["path"],
                    "command": module["command"],
                }
                for module in model_modules
            ],
        }
        save_modules([module for module in modules if module not in model_modules])
        save_llm_module(migrated)
        _ensure_single_active_llm(migrated)
        return migrated


def save_llm_module(module: dict[str, object]) -> None:
    temporary_path = LLM_CONFIG_PATH.with_suffix(".tmp")
    temporary_path.write_text(
        json.dumps(module, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    temporary_path.replace(LLM_CONFIG_PATH)


def _ensure_single_active_llm(module: dict[str, object]) -> None:
    active_models = [
        model for model in module["models"]
        if module_is_running(model["id"])
    ]
    for model in active_models[1:]:
        _stop_llm_model(model["id"])


def _stop_llm_model(model_id: str) -> None:
    stop_module(model_id)


def llm_module_data(module: dict[str, object] | None) -> dict[str, object] | None:
    if module is None:
        return None
    _ensure_single_active_llm(module)
    active_seen = False
    models = []
    for model in module["models"]:
        active = module_is_running(model["id"])
        if active and active_seen:
            active = False
        active_seen = active_seen or active
        models.append({**model, "active": active})
    return {**module, "models": models}


def toggle_llm_model(model_id: str, should_start: bool) -> dict[str, object]:
    with LLM_LOCK:
        module = load_llm_module()
        if module is None:
            raise KeyError("LLM module not found.")
        model = next((item for item in module["models"] if item["id"] == model_id), None)
        if model is None:
            raise KeyError("LLM model not found.")
        if should_start:
            for other in module["models"]:
                if other["id"] != model_id:
                    _stop_llm_model(other["id"])
            if not module_is_running(model_id):
                start_module(model)
        else:
            stop_module(model_id)
        return llm_module_data(module) or {}


def update_llm_module(payload: dict[str, object]) -> dict[str, object]:
    with LLM_LOCK:
        current = load_llm_module()
        validated = _validate_llm_module(payload, current)
        new_models = {model["id"]: model for model in validated["models"]}
        for old_model in (current or {}).get("models", []):
            replacement = new_models.get(old_model["id"])
            if replacement != old_model:
                _stop_llm_model(old_model["id"])
        save_llm_module(validated)
        return llm_module_data(validated) or {}


def delete_llm_module() -> None:
    with LLM_LOCK:
        module = load_llm_module()
        if module is not None:
            for model in module["models"]:
                _stop_llm_model(model["id"])
        LLM_CONFIG_PATH.unlink(missing_ok=True)


def get_module(modules: list[dict[str, str]], module_id: str) -> dict[str, str]:
    for module in modules:
        if module["id"] == module_id:
            return module
    raise KeyError("Module not found.")


def process_details(module_id: str) -> tuple[int, str, int] | None:
    pid_file = RUNTIME_PATH / f"{module_id}.pid"
    try:
        parts = pid_file.read_text(encoding="utf-8").split("|", 2)
        pid_text, started_text = parts[:2]
        pid = int(pid_text)
        result = subprocess.run(
            ["ps", "-p", str(pid), "-o", "lstart="],
            check=False,
            capture_output=True,
            text=True,
            timeout=2,
        )
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None
    if result.returncode != 0 or result.stdout.strip() != started_text.strip():
        return None
    try:
        process_group = int(parts[2].strip()) if len(parts) == 3 else os.getpgid(pid)
    except (OSError, ValueError):
        return None
    return pid, started_text.strip(), process_group


def process_group_is_running(process_group: int) -> bool:
    try:
        os.killpg(process_group, 0)
    except ProcessLookupError:
        return False
    except PermissionError as error:
        raise RuntimeError(f"Could not check process group {process_group}: {error}") from error
    return True


def module_is_running(module_id: str) -> bool:
    if process_details(module_id) is not None:
        PENDING_STARTS.pop(module_id, None)
        return True
    started_at = PENDING_STARTS.get(module_id)
    if started_at is not None and time.monotonic() - started_at < 5:
        return True
    PENDING_STARTS.pop(module_id, None)
    return False


def start_module(module: dict[str, str]) -> None:
    if os.uname().sysname != "Darwin":
        raise RuntimeError("Opening a separate Terminal window is supported on macOS.")
    configured_path = module["path"].strip()
    project_path = Path(configured_path).expanduser() if configured_path else Path.home()
    if not project_path.is_dir():
        raise ValueError("Choose an existing project folder before starting this app.")
    command = module["command"].replace("\r\n", "\n").replace("\r", "\n").strip()
    if not command:
        raise ValueError("Enter a terminal command before starting.")

    RUNTIME_PATH.mkdir(exist_ok=True)
    pid_file = RUNTIME_PATH / f"{module['id']}.pid"
    cancel_file = RUNTIME_PATH / f"{module['id']}.cancel"
    runner_path = RUNTIME_PATH / f"{module['id']}.command"
    cancel_file.unlink(missing_ok=True)
    path_entries = os.environ.get("PATH", "").split(os.pathsep)
    path_entries.extend(("/opt/homebrew/bin", "/opt/homebrew/sbin", "/usr/local/bin"))
    launch_path = os.pathsep.join(dict.fromkeys(path for path in path_entries if path))
    script = f"set -e\nexport PATH={shlex.quote(launch_path)}:\"$PATH\"\n{command}"
    shell_command = (
        f"cd -- {shlex.quote(str(project_path.resolve()))} && "
        f"printf '%s|%s|%s' \"$$\" \"$(ps -p $$ -o lstart=)\" \"$(ps -p $$ -o pgid=)\" "
        f"> {shlex.quote(str(pid_file))} && "
        f"if [ -e {shlex.quote(str(cancel_file))} ]; then exit 0; fi && "
        f"exec /bin/bash -lc {shlex.quote(script)}"
    )
    runner_path.write_text(f"#!/bin/bash\n{shell_command}\n", encoding="utf-8")
    runner_path.chmod(0o700)
    PENDING_STARTS[module["id"]] = time.monotonic()
    try:
        subprocess.run(
            ["open", "-a", "Terminal", str(runner_path)],
            check=True,
            capture_output=True,
            text=True,
            timeout=10,
        )
    except subprocess.CalledProcessError as error:
        PENDING_STARTS.pop(module["id"], None)
        detail = error.stderr.strip() or str(error)
        raise RuntimeError(f"Terminal could not start the app: {detail}") from error
    except (OSError, subprocess.TimeoutExpired) as error:
        PENDING_STARTS.pop(module["id"], None)
        raise RuntimeError(f"Could not open Terminal: {error}") from error


def stop_module(module_id: str) -> None:
    PENDING_STARTS.pop(module_id, None)
    RUNTIME_PATH.mkdir(exist_ok=True)
    cancel_file = RUNTIME_PATH / f"{module_id}.cancel"
    cancel_file.touch()
    details = process_details(module_id)
    if details is None:
        return
    _, _, process_group = details
    if process_group <= 1 or process_group == os.getpgrp():
        raise RuntimeError(f"Refusing to signal unsafe process group {process_group}.")
    try:
        os.killpg(process_group, signal.SIGINT)
    except ProcessLookupError:
        return
    except PermissionError as error:
        raise RuntimeError(f"Could not send Ctrl+C to process group {process_group}: {error}") from error

    deadline = time.monotonic() + STOP_TIMEOUT_SECONDS
    while process_group_is_running(process_group):
        if time.monotonic() >= deadline:
            raise RuntimeError(
                f"The app has not exited after Ctrl+C within {STOP_TIMEOUT_SECONDS} seconds. "
                "It may still be shutting down; check its Terminal output. It was not force-killed."
            )
        time.sleep(0.1)


class DashboardHandler(BaseHTTPRequestHandler):
    server_version = "LocalAppsDashboard/1.0"

    def log_message(self, _format: str, *_args: object) -> None:
        _ = (_format, _args)

    def _send_json(self, payload: object, status: int = 200) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self) -> dict[str, object]:
        if self.headers.get_content_type() != "application/json":
            raise ValueError("Send request data as application/json.")
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length > 16_384:
                raise ValueError("Request body is too large.")
            payload = json.loads(self.rfile.read(length))
        except (json.JSONDecodeError, ValueError) as error:
            raise ValueError(f"Invalid request: {error}") from error
        if not isinstance(payload, dict):
            raise ValueError("Expected a JSON object.")
        return payload

    def _is_local_host(self) -> bool:
        host = self.headers.get("Host", "")
        hostname = urlparse(f"//{host}").hostname
        if hostname not in ("127.0.0.1", "localhost"):
            self.send_error(403)
            return False
        return True

    def _module_data(self, module: dict[str, str]) -> dict[str, object]:
        return {**module, "active": module_is_running(module["id"])}

    def do_GET(self) -> None:
        if not self._is_local_host():
            return
        route = urlparse(self.path).path
        if route == "/api/modules":
            try:
                self._send_json([self._module_data(module) for module in load_modules()])
            except RuntimeError as error:
                self._send_json({"error": str(error)}, 500)
            return
        if route == "/api/llm-module":
            try:
                self._send_json(llm_module_data(load_llm_module()))
            except RuntimeError as error:
                self._send_json({"error": str(error)}, 500)
            return
        if route == "/" or route in ("/app.js", "/style.css"):
            file_path = ROOT / ("index.html" if route == "/" else route[1:])
            try:
                body = file_path.read_bytes()
            except OSError:
                self.send_error(404)
                return
            content_type = "text/html" if route == "/" else (
                "text/javascript" if route == "/app.js" else "text/css"
            )
            self.send_response(200)
            self.send_header("Content-Type", f"{content_type}; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        self.send_error(404)

    def do_POST(self) -> None:
        if not self._is_local_host():
            return
        route = urlparse(self.path).path.rstrip("/")
        try:
            modules = load_modules()
            if route == "/api/llm-module":
                self._send_json(update_llm_module(self._read_json()), 201)
                return
            if route.startswith("/api/llm-models/"):
                parts = route.split("/")
                if len(parts) != 5 or parts[4] != "toggle":
                    self.send_error(404)
                    return
                payload = self._read_json()
                should_start = payload.get("active")
                if not isinstance(should_start, bool):
                    raise ValueError("Active must be true or false.")
                self._send_json(toggle_llm_model(unquote(parts[3]), should_start))
                return
            if route == "/api/modules":
                payload = self._read_json()
                module = self._validated_module(payload)
                modules.append(module)
                save_modules(modules)
                self._send_json(self._module_data(module), 201)
                return
            if route.startswith("/api/modules/"):
                parts = route.split("/")
                if len(parts) != 5 or parts[4] not in ("start", "stop"):
                    self.send_error(404)
                    return
                module = get_module(modules, unquote(parts[3]))
                if parts[4] == "start":
                    if not module_is_running(module["id"]):
                        start_module(module)
                else:
                    stop_module(module["id"])
                self._send_json(self._module_data(module))
                return
            self.send_error(404)
        except KeyError as error:
            self._send_json({"error": str(error.args[0])}, 404)
        except ValueError as error:
            self._send_json({"error": str(error)}, 400)
        except (OSError, RuntimeError) as error:
            self._send_json({"error": str(error)}, 500)

    def do_PUT(self) -> None:
        if not self._is_local_host():
            return
        parts = urlparse(self.path).path.rstrip("/").split("/")
        if len(parts) != 4 or parts[:3] != ["", "api", "modules"]:
            self.send_error(404)
            return
        try:
            modules = load_modules()
            original = get_module(modules, unquote(parts[3]))
            updated = self._validated_module(self._read_json(), original["id"])
            original.update(updated)
            save_modules(modules)
            self._send_json(self._module_data(original))
        except KeyError as error:
            self._send_json({"error": str(error.args[0])}, 404)
        except ValueError as error:
            self._send_json({"error": str(error)}, 400)
        except (OSError, RuntimeError) as error:
            self._send_json({"error": str(error)}, 500)

    def do_DELETE(self) -> None:
        if not self._is_local_host():
            return
        if urlparse(self.path).path.rstrip("/") == "/api/llm-module":
            try:
                delete_llm_module()
                self._send_json({"ok": True})
            except (OSError, RuntimeError) as error:
                self._send_json({"error": str(error)}, 500)
            return
        parts = urlparse(self.path).path.rstrip("/").split("/")
        if len(parts) != 4 or parts[:3] != ["", "api", "modules"]:
            self.send_error(404)
            return
        try:
            modules = load_modules()
            module = get_module(modules, unquote(parts[3]))
            stop_module(module["id"])
            modules.remove(module)
            save_modules(modules)
            self._send_json({"ok": True})
        except KeyError as error:
            self._send_json({"error": str(error.args[0])}, 404)
        except (OSError, RuntimeError) as error:
            self._send_json({"error": str(error)}, 500)

    @staticmethod
    def _validated_module(
        payload: dict[str, object], module_id: str | None = None
    ) -> dict[str, str]:
        values = {}
        for field in ("name", "path", "command"):
            value = payload.get(field)
            if not isinstance(value, str):
                raise ValueError(f"{field.capitalize()} must be text.")
            values[field] = value.strip()
        values["command"] = values["command"].replace("\r\n", "\n").replace("\r", "\n")
        if not values["name"]:
            raise ValueError("Give this module a name.")
        if not values["command"]:
            raise ValueError("Enter a terminal command.")
        if _is_llm_command(values["command"]):
            raise ValueError("Configure llama-server commands in the dedicated LLM module.")
        return {"id": module_id or uuid.uuid4().hex, **values}


def main() -> None:
    load_modules()
    server = ThreadingHTTPServer((HOST, PORT), DashboardHandler)
    print(f"Local Apps Dashboard running at http://{HOST}:{PORT}")
    threading.Timer(0.8, webbrowser.open, args=(f"http://{HOST}:{PORT}",)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down dashboard.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
