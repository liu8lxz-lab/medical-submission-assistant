from __future__ import annotations

import importlib.util
import plistlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import URLError

import app


def load_manage_launchd():
    path = Path(__file__).resolve().parents[1] / "packaging" / "macos" / "manage_launchd.py"
    spec = importlib.util.spec_from_file_location("manage_launchd", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


class BackgroundServiceTests(unittest.TestCase):
    def test_runtime_status_file_contains_process_and_urls(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            status = app.write_runtime_status("127.0.0.1", 8765, data_root=tmp)
            path = Path(tmp) / "runtime" / "status.json"

            self.assertTrue(path.exists())
            self.assertEqual(status["host"], "127.0.0.1")
            self.assertEqual(status["port"], 8765)
            self.assertIn("pid", status)
            self.assertIn("started_at", status)
            self.assertEqual(status["urls"], [{"label": "Bound", "url": "http://127.0.0.1:8765"}])

    def test_launchd_plist_contains_service_contract(self) -> None:
        manage_launchd = load_manage_launchd()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "project"
            data_root = Path(tmp) / "data"
            root.mkdir()
            plist = manage_launchd.build_plist(root, "/usr/bin/python3", data_root=data_root)

        self.assertEqual(plist["Label"], "com.submission-assistant")
        self.assertEqual(plist["ProgramArguments"], ["/usr/bin/python3", str(root.resolve() / "app.py")])
        self.assertEqual(plist["WorkingDirectory"], str(root.resolve()))
        self.assertTrue(plist["RunAtLoad"])
        self.assertTrue(plist["KeepAlive"])
        self.assertEqual(plist["EnvironmentVariables"]["APP_HOST"], "0.0.0.0")
        self.assertEqual(plist["EnvironmentVariables"]["APP_PORT"], "8765")
        self.assertEqual(plist["EnvironmentVariables"]["SUBMISSION_ASSISTANT_DATA_DIR"], str(data_root.resolve()))
        self.assertEqual(plist["StandardOutPath"], str(data_root.resolve() / "logs" / "submission-assistant.log"))
        self.assertEqual(plist["StandardErrorPath"], str(data_root.resolve() / "logs" / "submission-assistant.err.log"))

    def test_write_plist_creates_logs_and_runtime_dirs(self) -> None:
        manage_launchd = load_manage_launchd()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "project"
            data_root = Path(tmp) / "data"
            launch_agents = Path(tmp) / "LaunchAgents"
            root.mkdir()
            path = launch_agents / "com.submission-assistant.plist"
            manage_launchd.write_plist(path, root, "/usr/bin/python3", data_root=data_root)

            self.assertTrue(path.exists())
            self.assertTrue((data_root / "logs").is_dir())
            self.assertTrue((data_root / "runtime").is_dir())
            loaded = plistlib.loads(path.read_bytes())
            self.assertEqual(loaded["Label"], "com.submission-assistant")

    def test_health_check_reports_ok_and_failure(self) -> None:
        manage_launchd = load_manage_launchd()

        class FakeResponse:
            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, tb):
                return False

            def getcode(self):
                return 200

        class OkOpener:
            def open(self, url, timeout):
                return FakeResponse()

        class FailingOpener:
            def open(self, url, timeout):
                raise URLError(OSError("connection refused"))

        with patch.object(manage_launchd, "build_opener", return_value=OkOpener()):
            self.assertTrue(manage_launchd.health_check("http://127.0.0.1:8765/")["ok"])
        with patch.object(manage_launchd, "build_opener", return_value=FailingOpener()):
            result = manage_launchd.health_check("http://127.0.0.1:8765/")

        self.assertFalse(result["ok"])
        self.assertIn("connection refused", result["error"])


if __name__ == "__main__":
    unittest.main()
