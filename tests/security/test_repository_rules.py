"""Defensive regression tests for the repository security gate.

Runs the real ``security_check.py`` scan and asserts it passes with no errors,
and checks the integrity of the policy artefacts. This is the test that enforces
the programme does not regress its own boundaries.
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
GATE = REPO_ROOT / "scripts" / "security" / "security_check.py"
POLICY = REPO_ROOT / "security" / "security-policy.json"
IPC_DIR = REPO_ROOT / "security" / "ipc-schemas"
WORKFLOW_DIR = REPO_ROOT / ".github" / "workflows"


def run_gate(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(GATE), *args],
        capture_output=True, text=True, cwd=str(REPO_ROOT), timeout=120,
    )


class SecurityGateTests(unittest.TestCase):
    def _run_gate_json(self, *args: str, json_flag: str) -> dict:
        """Run the gate, writing its JSON report into a fresh temporary directory.

        The exit status is verified *before* the report is consumed, and the
        report must exist inside that isolated directory. A fixed/shared path
        could otherwise serve a stale report from an earlier run when the
        scanner failed or wrote nothing.
        """
        with tempfile.TemporaryDirectory(prefix="szm-security-gate-") as tmp_dir:
            report_path = Path(tmp_dir) / "report.json"
            result = run_gate(*args, json_flag, str(report_path))
            self.assertEqual(
                result.returncode, 0,
                msg=(f"security gate exited {result.returncode}; refusing to consume "
                     f"its report:\n{result.stdout}{result.stderr}"),
            )
            self.assertTrue(
                report_path.is_file(),
                msg="security gate exited 0 but wrote no report into its isolated "
                    "temporary directory; refusing to consume any stale report",
            )
            return json.loads(report_path.read_text(encoding="utf-8"))

    def _expected_workflow_evidence(self) -> dict[str, str]:
        """Derive the per-workflow evidence the scanner must produce.

        Expectations are built from the real workflow files on disk (parsed
        independently here), mirroring the scanner's reporting contract in
        ``check_workflows``: each successfully parsed file yields
        ``workflows/<name>`` -> ``reviewed (<n> jobs, triggers: <...>)``.

        No-workflow, unparseable-workflow and unavailable-parser conditions
        fail here or against the report assertions in the caller; none of
        them can masquerade as a successful review.
        """
        if WORKFLOW_DIR.is_dir():
            workflow_files = sorted(
                p for p in WORKFLOW_DIR.iterdir() if p.suffix in (".yml", ".yaml")
            )
        else:
            workflow_files = []
        self.assertTrue(
            workflow_files,
            msg=f"no workflow files found under {WORKFLOW_DIR.relative_to(REPO_ROOT)}; "
                "there is no real workflow whose review could be evidenced",
        )
        try:
            import yaml
        except ImportError:
            self.fail(
                "PyYAML is unavailable in the test environment; workflow files cannot "
                "be parsed independently, so scanner workflow evidence cannot be "
                "trusted (an unavailable parser must not masquerade as a pass)"
            )

        expected: dict[str, str] = {}
        for path in workflow_files:
            relative = path.relative_to(REPO_ROOT).as_posix()
            try:
                data = yaml.safe_load(path.read_text(encoding="utf-8"))
            except Exception as exc:  # yaml.YAMLError or a read error: either way unreviewable
                self.fail(f"workflow file {relative} is not parseable YAML: {exc}")
            if not isinstance(data, dict):
                self.fail(
                    f"workflow file {relative} does not parse to a mapping; the scanner "
                    "cannot have reviewed it as a workflow"
                )
            # YAML 1.1 parses a bare `on:` key as boolean True; the scanner
            # normalises it back to "on" (see _load_yaml), so do the same.
            if True in data:
                data["on"] = data.pop(True)
            jobs = data.get("jobs")
            self.assertIsInstance(
                jobs, dict,
                msg=f"workflow file {relative} has no jobs mapping; "
                    "it cannot count as a reviewed workflow",
            )
            self.assertTrue(
                jobs,
                msg=f"workflow file {relative} declares no jobs; a "
                    "'reviewed (0 jobs, ...)' entry is not positive evidence of review",
            )
            triggers = data.get("on") or {}
            trigger_names = (
                set(triggers) if isinstance(triggers, (dict, list)) else {str(triggers)}
            )
            workflow_name = str(data.get("name") or path.name)
            # Dict assignment in sorted-file order mirrors the scanner (and
            # collapses duplicate workflow names exactly as its dict does).
            expected[f"workflows/{workflow_name}"] = (
                f"reviewed ({len(jobs)} jobs, triggers: "
                f"{', '.join(sorted(trigger_names)) or 'none'})"
            )
        return expected

    def test_gate_passes_with_no_errors(self) -> None:
        report = self._run_gate_json("scan", "--quiet", json_flag="--json")
        self.assertEqual(report["summary"]["errors"], 0)
        self.assertEqual(report["summary"]["worst"] in ("none", "info", "warning"), True)
        # Insufficient evidence (e.g. an unavailable YAML parser reported by
        # the scanner) is never a pass, even when it yields no error finding.
        self.assertEqual(
            report.get("unavailable_evidence"), [],
            msg=f"scanner reported insufficient evidence: {report.get('unavailable_evidence')}",
        )

    def test_gate_reports_checks_executed(self) -> None:
        expected_workflows = self._expected_workflow_evidence()
        report = self._run_gate_json("scan", "--quiet", json_flag="--json")
        checks = report["checks"]
        check_keys = set(checks)

        # Positive workflow evidence: the scanner's bare "workflows" key is
        # emitted only for "no workflow files found" / "insufficient evidence
        # (no parseable workflow)". It is therefore evidence of *failure* to
        # review, never a pass, and must not substitute for the per-workflow
        # entries of the real workflow files parsed above.
        self.assertNotIn(
            "workflows", check_keys,
            msg=f"bare 'workflows' check ({checks.get('workflows')!r}) is not evidence "
                "that any real workflow was parsed and reviewed",
        )
        workflow_unavailable = [
            entry for entry in report.get("unavailable_evidence", [])
            if "workflow" in str(entry).lower()
        ]
        self.assertEqual(
            workflow_unavailable, [],
            msg=f"scanner could not review every workflow: {workflow_unavailable}",
        )
        for key, expected_value in expected_workflows.items():
            self.assertIn(
                key, check_keys,
                msg=f"scanner produced no per-workflow evidence for real workflow "
                    f"{key!r}; workflow checks present: "
                    f"{sorted(k for k in check_keys if k.startswith('workflows'))}",
            )
            self.assertEqual(
                checks[key], expected_value,
                msg=f"per-workflow evidence for {key!r} does not match the workflow "
                    "actually parsed from disk (jobs/triggers)",
            )

        # Some categories report a single key; others are per-file/directory.
        # ("workflows" is deliberately absent here: it is covered, strictly,
        # by the per-workflow evidence assertions above.)
        top_level = ("ipc", "secrets", "shai-hulud", "exceptions", "agent",
                     "local-services")
        for expected in top_level:
            self.assertIn(expected, check_keys)
        for prefix in ("npm", "python", "electron", "ai-model"):
            self.assertTrue(any(k == prefix or k.startswith(prefix + "/") for k in check_keys),
                            msg=f"no {prefix} check: {check_keys}")

    def test_shai_hulud_scan_clean(self) -> None:
        report = self._run_gate_json("shai-hulud", json_flag="--json-out")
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
