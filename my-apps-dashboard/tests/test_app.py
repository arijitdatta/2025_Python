import json
import os
import subprocess
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from urllib.request import Request, urlopen

import app


class DashboardApiTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)
        self.config_patch = patch.object(app, "CONFIG_PATH", self.root / "modules.json")
        self.llm_config_patch = patch.object(app, "LLM_CONFIG_PATH", self.root / "llm_module.json")
        self.runtime_patch = patch.object(app, "RUNTIME_PATH", self.root / ".runtime")
        self.config_patch.start()
        self.llm_config_patch.start()
        self.runtime_patch.start()
        self.pending_patch = patch.dict(app.PENDING_STARTS, {}, clear=True)
        self.pending_patch.start()
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), app.DashboardHandler)
        self.thread = threading.Thread(target=self.server.serve_forever)
        self.thread.start()
        self.base_url = f"http://127.0.0.1:{self.server.server_port}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()
        self.pending_patch.stop()
        self.runtime_patch.stop()
        self.llm_config_patch.stop()
        self.config_patch.stop()
        self.temp_dir.cleanup()

    def request_json(self, path, method="GET", payload=None):
        data = json.dumps(payload).encode() if payload is not None else None
        request = Request(
            self.base_url + path,
            data=data,
            method=method,
            headers={"Content-Type": "application/json"},
        )
        with urlopen(request) as response:
            return response.status, json.loads(response.read())

    def test_first_load_creates_five_editable_modules(self):
        status, modules = self.request_json("/api/modules")
        self.assertEqual(status, 200)
        self.assertEqual(len(modules), 5)
        self.assertTrue(all(module["path"] == "" for module in modules))
        self.assertTrue(all(module["command"] for module in modules))
        self.assertTrue(app.CONFIG_PATH.exists())

    def test_module_can_be_added_edited_and_removed(self):
        _, modules = self.request_json("/api/modules")
        module_id = modules[0]["id"]
        _, added = self.request_json(
            "/api/modules",
            "POST",
            {"name": "Local API", "path": "/tmp", "command": "python3 app.py"},
        )
        self.assertEqual(added["name"], "Local API")
        _, edited = self.request_json(
            f"/api/modules/{module_id}",
            "PUT",
            {"name": "Updated", "path": "/tmp/project", "command": "mvn spring-boot:run"},
        )
        self.assertEqual(edited["name"], "Updated")
        status, result = self.request_json(f"/api/modules/{added['id']}", "DELETE")
        self.assertEqual(status, 200)
        self.assertTrue(result["ok"])

    def test_llm_server_modules_migrate_into_one_exclusive_module(self):
        standard = {
            "id": "standard-app",
            "name": "Python service",
            "path": "",
            "command": "python3 app.py",
        }
        servers = [
            {
                "id": f"model-{index}",
                "name": f"Model {index}",
                "path": "",
                "command": f"llama-server -m model-{index}.gguf --port 808{index}",
            }
            for index in range(3)
        ]
        app.save_modules([standard, *servers])

        module = app.load_llm_module()

        self.assertEqual(len(module["models"]), 3)
        self.assertEqual([model["id"] for model in module["models"]], [model["id"] for model in servers])
        self.assertEqual(app.load_modules(), [standard])
        self.assertTrue(app.LLM_CONFIG_PATH.exists())

    def test_llm_module_rejects_more_than_ten_models(self):
        payload = {
            "name": "Models",
            "models": [
                {"name": f"Model {index}", "path": "", "command": f"llama-server -m {index}.gguf"}
                for index in range(11)
            ],
        }
        with self.assertRaisesRegex(ValueError, "at most 10"):
            app._validate_llm_module(payload)

    def test_starting_a_different_llm_model_stops_the_previous_one(self):
        project_path = self.root / "models"
        project_path.mkdir()
        module = {
            "id": "llm-module",
            "name": "LLM Module",
            "models": [
                {"id": "model-a", "name": "Model A", "path": str(project_path), "command": "llama-server -m a.gguf"},
                {"id": "model-b", "name": "Model B", "path": str(project_path), "command": "llama-server -m b.gguf"},
            ],
        }
        app.save_llm_module(module)
        with patch.object(app.os, "uname", return_value=type("Uname", (), {"sysname": "Darwin"})()):
            with patch.object(app.subprocess, "run") as run:
                app.toggle_llm_model("model-a", True)
                self.assertIn("model-a", app.PENDING_STARTS)

                result = app.toggle_llm_model("model-b", True)

        self.assertNotIn("model-a", app.PENDING_STARTS)
        self.assertIn("model-b", app.PENDING_STARTS)
        self.assertTrue((app.RUNTIME_PATH / "model-a.cancel").exists())
        self.assertEqual([model["id"] for model in result["models"] if model["active"]], ["model-b"])
        self.assertEqual(run.call_count, 2)

    def test_disabling_current_llm_model_allows_no_model_running(self):
        module = {
            "id": "llm-module",
            "name": "LLM Module",
            "models": [
                {"id": "model-a", "name": "Model A", "path": "", "command": "llama-server -m a.gguf"},
            ],
        }
        app.save_llm_module(module)
        app.PENDING_STARTS["model-a"] = app.time.monotonic()

        result = app.toggle_llm_model("model-a", False)

        self.assertEqual(result["models"][0]["active"], False)
        self.assertNotIn("model-a", app.PENDING_STARTS)

    def test_accepts_multiline_python_setup_commands(self):
        command = (
            "python3 -m venv .venv\n"
            "source .venv/bin/activate\n"
            "pip install -r requirements.txt\n"
            "python app.py"
        )
        _, module = self.request_json(
            "/api/modules",
            "POST",
            {
                "name": "Python service",
                "path": "/tmp",
                "command": command.replace("\n", "\r\n"),
            },
        )
        self.assertEqual(module["command"], command)

    def test_launch_opens_terminal_with_quoted_project_path(self):
        project_path = self.root / "project folder"
        project_path.mkdir()
        module = {
            "id": "test-module",
            "name": "Test",
            "path": str(project_path),
            "command": (
                "python3 -m venv .venv\n"
                "source .venv/bin/activate\n"
                "pip install -r requirements.txt\n"
                "python app.py"
            ),
        }
        with patch.object(app.subprocess, "run") as run:
            app.start_module(module)
        args = run.call_args.args[0]
        self.assertEqual(args[:3], ["open", "-a", "Terminal"])
        runner_script = Path(args[3]).read_text(encoding="utf-8")
        self.assertIn("project folder", runner_script)
        self.assertIn("export PATH=", runner_script)
        self.assertIn("/opt/homebrew/bin", runner_script)
        self.assertIn("source .venv/bin/activate", runner_script)
        self.assertIn("pip install -r requirements.txt", runner_script)
        self.assertTrue(Path(args[3]).stat().st_mode & 0o100)
        syntax_check = app.subprocess.run(
            ["/bin/bash", "-n", str(args[3])],
            check=False,
            capture_output=True,
            text=True,
        )
        self.assertEqual(syntax_check.returncode, 0, syntax_check.stderr)
        self.assertTrue(app.module_is_running("test-module"))

    def test_terminal_launcher_preserves_dashboard_path_for_commands(self):
        project_path = self.root / "project"
        project_path.mkdir()
        fake_bin = self.root / "fake bin"
        fake_bin.mkdir()
        fake_server = fake_bin / "llama-server"
        fake_server.write_text("#!/bin/sh\nprintf 'llama-server-found'\n", encoding="utf-8")
        fake_server.chmod(0o700)
        module = {
            "id": "path-check",
            "name": "PATH check",
            "path": str(project_path),
            "command": "command -v llama-server",
        }
        with patch.dict(os.environ, {"PATH": str(fake_bin)}):
            with patch.object(app.subprocess, "run") as run:
                app.start_module(module)
        runner_path = Path(run.call_args.args[0][3])
        result = subprocess.run(
            ["/bin/bash", str(runner_path)],
            check=False,
            capture_output=True,
            text=True,
            env={"HOME": str(self.root), "PATH": "/usr/bin:/bin"},
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), str(fake_server))
        pid_record = (app.RUNTIME_PATH / "path-check.pid").read_text(encoding="utf-8").split("|", 2)
        self.assertEqual(len(pid_record), 3)
        self.assertTrue(pid_record[2].strip().isdigit())

    def test_launch_without_a_folder_uses_home_directory(self):
        command = (
            "llama-server \\\n"
            "  -hf Lewdiculous/L3-8B-Stheno-v3.2-GGUF-IQ-Imatrix:Q4_K_M \\\n"
            "  -c 4096 \\\n"
            "  -ngl 99 \\\n"
            "  --port 8080"
        )
        module = {
            "id": "llama-server",
            "name": "Llama Server",
            "path": "",
            "command": command,
        }
        with patch.object(app.Path, "home", return_value=self.root):
            with patch.object(app.subprocess, "run") as run:
                app.start_module(module)
        runner_script = Path(run.call_args.args[0][3]).read_text(encoding="utf-8")
        self.assertIn(f"cd -- {self.root.resolve()}", runner_script)
        self.assertIn("-hf Lewdiculous/L3-8B-Stheno-v3.2-GGUF-IQ-Imatrix:Q4_K_M", runner_script)
        syntax_check = app.subprocess.run(
            ["/bin/bash", "-n", str(run.call_args.args[0][3])],
            check=False,
            capture_output=True,
            text=True,
        )
        self.assertEqual(syntax_check.returncode, 0, syntax_check.stderr)

    def test_stop_cancels_a_launch_that_has_not_written_its_pid_yet(self):
        app.PENDING_STARTS["test-module"] = app.time.monotonic()
        app.stop_module("test-module")
        self.assertFalse(app.module_is_running("test-module"))
        self.assertTrue((app.RUNTIME_PATH / "test-module.cancel").exists())

    def test_stop_sends_ctrl_c_to_the_process_group_and_waits_for_exit(self):
        with patch.object(app, "process_details", return_value=(123, "started", 456)):
            with patch.object(app.os, "getpgrp", return_value=789):
                with patch.object(app.os, "killpg") as killpg:
                    with patch.object(app, "process_group_is_running", side_effect=[True, False]):
                        with patch.object(app.time, "sleep") as sleep:
                            app.stop_module("spring-app")

        killpg.assert_called_once_with(456, app.signal.SIGINT)
        sleep.assert_called_once_with(0.1)

    def test_stop_does_not_force_kill_when_graceful_shutdown_times_out(self):
        with patch.object(app, "process_details", return_value=(123, "started", 456)):
            with patch.object(app.os, "getpgrp", return_value=789):
                with patch.object(app.os, "killpg") as killpg:
                    with patch.object(app, "process_group_is_running", return_value=True):
                        with patch.object(app, "STOP_TIMEOUT_SECONDS", 0):
                            with self.assertRaisesRegex(RuntimeError, "was not force-killed"):
                                app.stop_module("spring-app")

        killpg.assert_called_once_with(456, app.signal.SIGINT)


if __name__ == "__main__":
    unittest.main()
