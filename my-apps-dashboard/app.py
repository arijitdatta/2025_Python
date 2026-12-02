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
RUNTIME_PATH = ROOT / ".runtime"
HOST = "127.0.0.1"
PORT = int(os.environ.get("DASHBOARD_PORT", "8765"))
PENDING_STARTS: dict[str, float] = {}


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


def get_module(modules: list[dict[str, str]], module_id: str) -> dict[str, str]:
    for module in modules:
        if module["id"] == module_id:
            return module
    raise KeyError("Module not found.")


def process_details(module_id: str) -> tuple[int, str] | None:
    pid_file = RUNTIME_PATH / f"{module_id}.pid"
    try:
        pid_text, started_text = pid_file.read_text(encoding="utf-8").split("|", 1)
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
    return pid, started_text.strip()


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
        f"printf '%s|%s' \"$$\" \"$(ps -p $$ -o lstart=)\" "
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
    pid, _ = details
    try:
        os.kill(pid, signal.SIGTERM)
    except ProcessLookupError:
        return
    except PermissionError as error:
        raise RuntimeError(f"Could not stop process {pid}: {error}") from error


class DashboardHandler(BaseHTTPRequestHandler):
    server_version = "LocalAppsDashboard/1.0"

    def log_message(self, _format: str, *_args: object) -> None:
        return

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
