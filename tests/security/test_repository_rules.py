"""Defensive regression tests for the repository security gate.

Runs the real ``security_check.py`` scan and asserts it passes with no errors,
and checks the integrity of the policy artefacts. This is the test that enforces
the programme does not regress its own boundaries.
"""

from __future__ import annotations

import json
import subprocess
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
GATE = REPO_ROOT / "scripts" / "security" / "security_check.py"
POLICY = REPO_ROOT / "security" / "security-policy.json"
IPC_DIR = REPO_ROOT / "security" / "ipc-schemas"


def run_gate(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(GATE), *args],
        capture_output=True, text=True, cwd=str(REPO_ROOT), timeout=120,
    )


class SecurityGateTests(unittest.TestCase):
    def test_gate_passes_with_no_errors(self) -> None:
        result = run_gate("scan", "--quiet", "--json", "/tmp/_szm_sec_report.json")
        self.assertEqual(result.returncode, 0, msg=result.stdout + result.stderr)
        report = json.loads(Path("/tmp/_szm_sec_report.json").read_text(encoding="utf-8"))
        self.assertEqual(report["summary"]["errors"], 0)
        self.assertEqual(report["summary"]["worst"] in ("none", "info", "warning"), True)

    def test_gate_reports_checks_executed(self) -> None:
        run_gate("scan", "--quiet", "--json", "/tmp/_szm_sec_report2.json")
        report = json.loads(Path("/tmp/_szm_sec_report2.json").read_text(encoding="utf-8"))
        check_keys = set(report["checks"])
        # Some categories report a single key; others are per-file/directory.
        top_level = ("workflows", "ipc", "secrets", "shai-hulud", "exceptions", "agent",
                     "local-services")
        for expected in top_level:
            self.assertIn(expected, check_keys)
        for prefix in ("npm", "python", "electron", "ai-model"):
            self.assertTrue(any(k == prefix or k.startswith(prefix + "/") for k in check_keys),
                            msg=f"no {prefix} check: {check_keys}")

    def test_shai_hulud_scan_clean(self) -> None:
        result = run_gate("shai-hulud", "--json-out", "/tmp/_szm_shai.json")
        self.assertEqual(result.returncode, 0, msg=result.stdout + result.stderr)
        report = json.loads(Path("/tmp/_szm_shai.json").read_text(encoding="utf-8"))
        self.assertEqual(report["summary"]["errors"], 0)


class PolicyIntegrityTests(unittest.TestCase):
    def test_policy_is_valid_json_with_required_sections(self) -> None:
        policy = json.loads(POLICY.read_text(encoding="utf-8"))
        for section in ("trusted_npm_registries", "trusted_pypi_indexes", "approved_actions",
                        "electron", "command_gate", "agent", "shai_hulud", "model_loading"):
            self.assertIn(section, policy)

    def test_approved_actions_are_sha_pinned(self) -> None:
        policy = json.loads(POLICY.read_text(encoding="utf-8"))
        import re

        sha = re.compile(r"^[0-9a-f]{40}$")
        for name, entry in policy["approved_actions"].items():
            if name.startswith("$") or not isinstance(entry, dict):
                continue  # skip $comment and non-action entries
            self.assertTrue(sha.match(entry["sha"]), msg=f"{name} not SHA-pinned")

    def test_electron_policy_requires_safe_defaults(self) -> None:
        policy = json.loads(POLICY.read_text(encoding="utf-8"))
        electron = policy["electron"]
        self.assertTrue(electron["contextIsolation"])
        self.assertFalse(electron["nodeIntegration"])
        self.assertTrue(electron["sandbox"])

    def test_command_gate_is_deny_by_default(self) -> None:
        policy = json.loads(POLICY.read_text(encoding="utf-8"))
        gate = policy["command_gate"]
        # No overlap between allow and deny.
        self.assertEqual(set(gate["allow"]) & set(gate["deny"]), set())
        # Dangerous programs are denied.
        for dangerous in ("curl", "wget", "rm", "sudo", "bash", "sh", "eval"):
            self.assertIn(dangerous, gate["deny"])


class IpcSchemaTests(unittest.TestCase):
    def test_required_schemas_exist(self) -> None:
        for name in ("engineering-ask.schema.json", "knowledge-export.schema.json"):
            self.assertTrue((IPC_DIR / name).is_file(), msg=name)

    def test_schemas_reject_additional_properties(self) -> None:
        for path in IPC_DIR.glob("*.schema.json"):
            schema = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(schema["type"], "object")
            self.assertIs(schema["additionalProperties"], False, msg=path.name)


class ExceptionsRegisterTests(unittest.TestCase):
    def test_exceptions_register_valid(self) -> None:
        data = json.loads((REPO_ROOT / "security" / "exceptions.json").read_text(encoding="utf-8"))
        self.assertIn("exceptions", data)
        for entry in data["exceptions"]:
            self.assertIn("owner", entry)
            self.assertIn("reason", entry)
            self.assertIn("review_by", entry)


class SecretAllowlistTests(unittest.TestCase):
    def test_allowlist_entries_have_review_dates(self) -> None:
        data = json.loads((REPO_ROOT / "security" / "secret-allowlist.json").read_text(encoding="utf-8"))
        for entry in data["allow"]:
            self.assertIn("path", entry)
            self.assertIn("rule", entry)
            self.assertIn("review_by", entry)


if __name__ == "__main__":
    unittest.main()
