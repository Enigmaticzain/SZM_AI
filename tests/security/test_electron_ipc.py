"""Defensive regression tests for the Electron and IPC hardening.

Static, source-level checks that the Electron main process keeps its security
boundaries, and that the IPC typed schemas reject injected fields. No Electron
process is launched.
"""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "scripts" / "security"))

import szm_security as sec  # noqa: E402

MAIN = REPO_ROOT / "main.cjs"
PRELOAD = REPO_ROOT / "preload.cjs"
IPC_DIR = REPO_ROOT / "security" / "ipc-schemas"


class ElectronMainHardeningTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.text = MAIN.read_text(encoding="utf-8")

    def test_context_isolation_and_no_node_integration(self) -> None:
        self.assertIn("contextIsolation: true", self.text)
        self.assertIn("nodeIntegration: false", self.text)

    def test_sandbox_enabled(self) -> None:
        self.assertIn("sandbox: true", self.text)

    def test_no_no_sandbox_flag(self) -> None:
        self.assertNotIn("--no-sandbox", self.text)

    def test_navigation_policy_present(self) -> None:
        self.assertIn("setWindowOpenHandler", self.text)
        self.assertIn("setNavigationPolicy", self.text)

    def test_permission_handler_present(self) -> None:
        self.assertIn("setPermissionRequestHandler", self.text)

    def test_csp_applied(self) -> None:
        self.assertIn("Content-Security-Policy", self.text)

    def test_sender_validation_present(self) -> None:
        self.assertIn("isTrustedSender", self.text)
        self.assertIn("senderFrame", self.text)

    def test_ipc_schema_validation_present(self) -> None:
        self.assertIn("validateIpc", self.text)
        self.assertIn("SCHEMAS", self.text)

    def test_execfile_uses_argv_not_shell(self) -> None:
        self.assertIn("execFile", self.text)
        self.assertIn("shell: false", self.text)

    def test_dev_url_restricted_to_loopback(self) -> None:
        self.assertIn("127.0.0.1", self.text)
        self.assertIn("localhost", self.text)


class PreloadSurfaceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.text = PRELOAD.read_text(encoding="utf-8")

    def test_uses_context_bridge(self) -> None:
        self.assertIn("contextBridge", self.text)
        self.assertIn("exposeInMainWorld", self.text)

    def test_no_node_exposure(self) -> None:
        # The preload must not expose require, process, or raw ipcMain.
        for dangerous in ("require(\"fs\")", "require('fs')", "ipcMain", "remote"):
            self.assertNotIn(dangerous, self.text)

    def test_only_bound_ipc_methods(self) -> None:
        self.assertIn("ipcRenderer.invoke", self.text)


class IpcSchemaValidationTests(unittest.TestCase):
    def _schema(self, name: str) -> dict:
        return json.loads((IPC_DIR / name).read_text(encoding="utf-8"))

    def test_engineering_ask_rejects_unknown_field(self) -> None:
        schema = self._schema("engineering-ask.schema.json")
        errors = sec.validate_message({"question": "hi", "evil": 1}, schema)
        self.assertTrue(errors)

    def test_engineering_ask_rejects_overlong(self) -> None:
        schema = self._schema("engineering-ask.schema.json")
        errors = sec.validate_message({"question": "x" * 2001}, schema)
        self.assertTrue(errors)

    def test_knowledge_export_rejects_unsafe_name(self) -> None:
        schema = self._schema("knowledge-export.schema.json")
        errors = sec.validate_message({"data": "x", "suggestedName": "../evil.json"}, schema)
        self.assertTrue(errors)

    def test_knowledge_export_rejects_non_string_data(self) -> None:
        schema = self._schema("knowledge-export.schema.json")
        errors = sec.validate_message({"data": 123}, schema)
        self.assertTrue(errors)

    def test_knowledge_export_accepts_valid(self) -> None:
        schema = self._schema("knowledge-export.schema.json")
        errors = sec.validate_message({"data": "{}", "suggestedName": "base.json"}, schema)
        self.assertEqual(errors, [])


class LauncherScriptTests(unittest.TestCase):
    def test_launchers_do_not_pass_no_sandbox(self) -> None:
        for script in ("scripts/run-desktop.mjs", "scripts/desktop-dev.mjs"):
            text = (REPO_ROOT / script).read_text(encoding="utf-8")
            self.assertNotIn("--no-sandbox", text, msg=script)


if __name__ == "__main__":
    unittest.main()
