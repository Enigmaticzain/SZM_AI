#!/usr/bin/env python3
"""SZM_AI defensive security gate.

Runs repository-level security checks driven by ``security/security-policy.json``
and exposes isolated inspection tools for untrusted artefacts (archives, project
files, model files, IPC messages, release manifests).

Adapted from the SZM Forge security programme (PR #227) so both repositories
share one compatible security architecture. SZM_AI-specific boundaries —
Electron hardening, typed IPC schemas, AI/model acquisition and the
capability-gated command execution policy — are checked here.

Design rules
------------
* Standard library only for repository checks; PyYAML is used when available and
  its absence is reported as *insufficient evidence*, never as a pass.
* Nothing is executed, imported or installed by this tool.
* Exit status is non-zero when a finding at or above ``--fail-on`` is present.

Usage
-----
    python3 scripts/security/security_check.py scan
    python3 scripts/security/security_check.py scan --json security-report.json --markdown security-report.md
    python3 scripts/security/security_check.py shai-hulud
    python3 scripts/security/security_check.py inspect-archive dist/app.tar.gz
    python3 scripts/security/security_check.py inspect-project project.szm
    python3 scripts/security/security_check.py inspect-model model.safetensors
    python3 scripts/security/security_check.py verify-manifest manifest.json dist/app
    python3 scripts/security/security_check.py write-manifest dist/app manifest.json
    python3 scripts/security/security_check.py validate-ipc security/ipc-schemas/engineering-ask.schema.json msg.json
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import os
import re
import sys
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any, Iterable, Sequence

sys.path.insert(0, str(Path(__file__).resolve().parent))

import szm_security as sec  # noqa: E402  (local sibling module)

REPO_ROOT = Path(__file__).resolve().parents[2]
POLICY_PATH = REPO_ROOT / "security" / "security-policy.json"
SECRET_ALLOWLIST = REPO_ROOT / "security" / "secret-allowlist.json"
EXCEPTIONS_REGISTER = REPO_ROOT / "security" / "exceptions.json"
IPC_SCHEMA_DIR = REPO_ROOT / "security" / "ipc-schemas"

SEVERITY_ORDER = {"info": 0, "warning": 1, "error": 2}
# SZM_AI ships a single root npm workspace.
ACTIVE_NPM_DIRS = (".",)
VENDOR_PREFIXES = ("node_modules/", ".venv/", "dist/", "build/", "LegendaryAI_Assistant/venv/")
TEXT_SKIP_SUFFIXES = (
    ".png", ".jpg", ".jpeg", ".gif", ".pdf", ".zip", ".gz", ".xz", ".tar", ".whl",
    ".so", ".dylib", ".dll", ".exe", ".bin", ".step", ".stp", ".stl", ".dxf",
    ".3mf", ".glb", ".gltf", ".npy", ".npz", ".onnx", ".safetensors", ".ttf", ".woff", ".woff2",
    ".ipynb",
)
SHA_RE = re.compile(r"^[0-9a-f]{40}$")
USES_RE = re.compile(r"^\s*(?:-\s*)?uses:\s*[\"']?([^\"'\s#]+)", re.MULTILINE)


# ---------------------------------------------------------------------------
# Reporting
# ---------------------------------------------------------------------------

@dataclass
class Finding:
    rule: str
    severity: str
    path: str
    message: str
    category: str = ""

    def as_dict(self) -> dict[str, str]:
        return {
            "rule": self.rule,
            "severity": self.severity,
            "path": self.path,
            "message": self.message,
            "category": self.category,
        }


@dataclass
class Report:
    findings: list[Finding] = field(default_factory=list)
    checks: dict[str, str] = field(default_factory=dict)  # name -> result summary
    unavailable: list[str] = field(default_factory=list)

    def add(self, rule: str, severity: str, path: str, message: str, category: str = "") -> None:
        self.findings.append(Finding(rule, severity, path, message, category))

    def extend(self, findings: Iterable[Finding]) -> None:
        self.findings.extend(findings)

    def count(self, severity: str) -> int:
        return sum(1 for finding in self.findings if finding.severity == severity)

    def worst(self) -> str:
        if not self.findings:
            return "none"
        return max((f.severity for f in self.findings), key=lambda s: SEVERITY_ORDER[s])

    def as_dict(self) -> dict[str, Any]:
        return {
            "generated_on": date.today().isoformat(),
            "repository_root": str(REPO_ROOT),
            "policy": str(POLICY_PATH.relative_to(REPO_ROOT)),
            "summary": {
                "errors": self.count("error"),
                "warnings": self.count("warning"),
                "info": self.count("info"),
                "worst": self.worst(),
            },
            "checks": self.checks,
            "unavailable_evidence": self.unavailable,
            "findings": [f.as_dict() for f in sorted(
                self.findings, key=lambda f: (-SEVERITY_ORDER[f.severity], f.rule, f.path))],
        }

    def to_markdown(self) -> str:
        lines = [
            "# SZM_AI security gate report",
            "",
            f"- Generated: {date.today().isoformat()}",
            f"- Errors: **{self.count('error')}** · Warnings: **{self.count('warning')}** · Info: {self.count('info')}",
            "",
            "## Checks executed",
            "",
            "| Check | Result |",
            "| --- | --- |",
        ]
        for name, outcome in self.checks.items():
            lines.append(f"| `{name}` | {outcome} |")
        if self.unavailable:
            lines += ["", "## Insufficient evidence", ""]
            lines += [f"- {item}" for item in self.unavailable]
        if self.findings:
            lines += ["", "## Findings", "", "| Severity | Rule | Path | Detail |", "| --- | --- | --- | --- |"]
            for finding in sorted(self.findings, key=lambda f: (-SEVERITY_ORDER[f.severity], f.rule, f.path)):
                detail = finding.message.replace("|", "\\|")
                lines.append(f"| {finding.severity} | `{finding.rule}` | `{finding.path}` | {detail} |")
        else:
            lines += ["", "No findings. Absence of findings is **not** proof that the project is secure.", ""]
        lines.append("")
        return "\n".join(lines)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def load_policy(path: Path = POLICY_PATH) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _read_text(path: Path, limit: int = 1 * sec.MB) -> str:
    try:
        data = path.read_bytes()[:limit]
    except OSError:
        return ""
    return data.decode("utf-8", "replace")


def _is_vendored(relative: str) -> bool:
    return relative.startswith(VENDOR_PREFIXES)


def iter_tracked_files(root: Path = REPO_ROOT) -> list[str]:
    """Return repository-relative POSIX paths, preferring ``git ls-files``."""
    try:
        import subprocess

        out = subprocess.run(
            ["git", "-C", str(root), "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
            capture_output=True, check=True, timeout=120,
        ).stdout
        return [p.decode("utf-8", "surrogateescape") for p in out.split(b"\x00") if p]
    except Exception:  # pragma: no cover - non-git checkout
        paths: list[str] = []
        for path in root.rglob("*"):
            if path.is_file() and ".git/" not in path.as_posix():
                paths.append(path.relative_to(root).as_posix())
        return paths


def _load_yaml(text: str) -> Any:
    try:
        import yaml
    except ModuleNotFoundError:  # pragma: no cover - CI installs pyyaml
        return None
    try:
        document = yaml.safe_load(text)
    except Exception:
        return None
    if isinstance(document, dict) and True in document:  # YAML 1.1 parses bare `on:` as boolean
        document["on"] = document.pop(True)
    return document


def workflow_files(root: Path = REPO_ROOT) -> list[Path]:
    directory = root / ".github" / "workflows"
    if not directory.is_dir():
        return []
    return sorted(p for p in directory.iterdir() if p.suffix in (".yml", ".yaml"))


# ---------------------------------------------------------------------------
# Check: GitHub Actions workflow security
# ---------------------------------------------------------------------------

def check_workflows(report: Report, policy: dict[str, Any], root: Path = REPO_ROOT) -> None:
    files = workflow_files(root)
    if not files:
        report.checks["workflows"] = "no workflow files found"
        return
    approved = policy.get("approved_actions", {})
    exceptions = policy.get("workflow_exceptions", {})
    parsed_any = False
    for path in files:
        relative = path.relative_to(root).as_posix()
        name = path.name
        text = _read_text(path, 4 * sec.MB)
        data = _load_yaml(text)
        if data is None:
            report.unavailable.append(
                f"{relative}: workflow could not be parsed (PyYAML missing or invalid YAML)")
            # fall back to a textual review so a missing parser cannot hide a tag pin
            for match in USES_RE.finditer(text):
                ref = match.group(1)
                if not _pinned(ref):
                    report.add("WF002", "error", relative,
                               f"action not pinned to a full commit SHA: {ref}", "github-actions")
            continue
        parsed_any = True
        if not isinstance(data, dict):
            report.add("WF000", "error", relative, "workflow root is not a mapping", "github-actions")
            continue
        workflow_name = str(data.get("name") or name)
        triggers = data.get("on") or data.get("true") or {}
        trigger_names = set(triggers) if isinstance(triggers, (dict, list)) else {str(triggers)}
        top_permissions = data.get("permissions")
        jobs = data.get("jobs") or {}
        if not isinstance(jobs, dict):
            jobs = {}

        # WF006 - permissions hygiene
        if top_permissions is None:
            missing = []
            for job_name, job in jobs.items():
                if not isinstance(job, dict) or not isinstance(job.get("permissions"), dict):
                    missing.append(job_name)
            if missing:
                report.add("WF005", "warning", relative,
                           "no default permissions declared for: " + ", ".join(sorted(missing)[:5]),
                           "github-actions")
        else:
            problems = _permission_problems(top_permissions, top_level=True)
            for problem in problems:
                report.add("WF006", "error", relative, problem, "github-actions")

        write_scopes = _has_write_scope(top_permissions, jobs)

        # WF001 - pull_request_target with untrusted checkout
        if "pull_request_target" in trigger_names:
            heads = re.findall(r"ref:\s*\$\{\{\s*github\.event\.pull_request\.head\.(?:sha|ref)\s*\}\}", text)
            repo_heads = re.findall(r"repository:\s*\$\{\{\s*github\.event\.pull_request\.head\.repo", text)
            if heads or repo_heads:
                report.add("WF001", "error", relative,
                           "pull_request_target checks out untrusted PR code while holding repository secrets",
                           "github-actions")
            else:
                report.add("WF014", "warning", relative,
                           "pull_request_target is used; confirm no untrusted code or PR text is executed",
                           "github-actions")

        # WF003/WF002/WF004 - action pinning
        for match in USES_RE.finditer(text):
            ref = match.group(1)
            if ref.startswith("./") or ref.startswith("docker://"):
                continue
            action, _, version = ref.partition("@")
            if not version:
                report.add("WF002", "error", relative, f"action has no version: {action}", "github-actions")
                continue
            if not SHA_RE.match(version):
                report.add("WF002", "error", relative,
                           f"action pinned to mutable ref {version!r} instead of a commit SHA: {action}",
                           "github-actions")
                continue
            registry_key = _registered_action(action, approved)
            if registry_key is None:
                report.add("WF003", "error", relative,
                           f"action {action} is not in the approved action registry", "github-actions")
                continue
            expected = str(approved[registry_key].get("sha", ""))
            if expected and version != expected:
                report.add("WF004", "error", relative,
                           f"action {action} pinned to {version} but policy records {expected} "
                           f"({approved[registry_key].get('version')})", "github-actions")

        # WF007 - checkout credentials persisted
        for block in re.finditer(r"uses:\s*[\"']?actions/checkout@[^\n]*\n((?:\s{2,}[^\n]*\n)*)", text):
            body = block.group(1)
            if "persist-credentials" not in body and not write_scopes:
                report.add("WF007", "warning", relative,
                           "actions/checkout keeps the repository token in .git/config; set persist-credentials: false",
                           "github-actions")

        # WF008 - self-hosted runners
        for runner in re.findall(r"runs-on:\s*(.+)", text):
            if "self-hosted" in runner:
                report.add("WF008", "error", relative,
                           f"self-hosted runner declared ({runner.strip()}); requires owner approval and a "
                           "dedicated untrusted-build policy", "github-actions")

        # WF009/WF010 - expression injection into shell
        for expr in re.findall(r"\$\{\{\s*([^}]+)\}\}", text):
            expr = expr.strip()
            if expr.startswith("secrets.") and _inside_run(text, expr):
                report.add("WF009", "error", relative,
                           f"secret {expr} is interpolated into a shell command", "github-actions")
            if re.match(r"github\.(?:event|head_ref)", expr) and _inside_run(text, expr):
                report.add("WF010", "warning", relative,
                           f"untrusted expression {expr} is used directly in a shell command", "github-actions")

        # WF011 - secrets in workflow_run / release jobs without environment
        if "workflow_run" in trigger_names and re.search(r"\$\{\{\s*secrets\.", text):
            report.add("WF011", "warning", relative,
                       "workflow_run with secrets: verify the run cannot be triggered by fork code",
                       "github-actions")
        publish_markers = ("action-gh-release@", "gh release create", "publish-release")
        for job_name, job in jobs.items():
            if not isinstance(job, dict):
                continue
            job_text = json.dumps(job, default=str)
            publishes = any(marker in job_text for marker in publish_markers)
            if publishes and "environment" not in job:
                report.add("WF015", "warning", relative,
                           f"publishing job {job_name!r} has no protected environment or signing boundary",
                           "github-actions")

        # WF016 - cache use in privileged contexts
        if "actions/cache" in text and re.search(r"\$\{\{\s*secrets\.", text):
            report.add("WF016", "info", relative,
                       "dependency cache is used in a job that also uses secrets; keep cache keys "
                       "per-trust-boundary (see docs/security/GITHUB_ACTIONS_HARDENING.md)",
                       "github-actions")

        report.checks[f"workflows/{workflow_name}"] = (
            f"reviewed ({len(jobs)} jobs, triggers: {', '.join(sorted(trigger_names)) or 'none'})")

    if not parsed_any:
        report.checks.setdefault("workflows", "insufficient evidence (no parseable workflow)")


def _registered_action(action: str, approved: dict[str, Any]) -> str | None:
    """Resolve ``org/repo/sub/path`` to the registry entry ``org/repo``."""
    if action in approved:
        return action
    parts = action.split("/")
    while len(parts) > 2:
        parts.pop()
        candidate = "/".join(parts)
        if candidate in approved:
            return candidate
    return None


def _pinned(ref: str) -> bool:
    _, _, version = ref.partition("@")
    return bool(SHA_RE.match(version))


def _inside_run(text: str, expression: str) -> bool:
    """Heuristic: is ``${{ expression }}`` present on a ``run:`` scalar?"""
    token = "${{ " + expression + " }}"
    for line in text.splitlines():
        stripped = line.strip()
        if token in line and (stripped.startswith("run:") or stripped.startswith("- run:")):
            return True
    return False


def _permission_problems(permissions: Any, *, top_level: bool) -> list[str]:
    problems: list[str] = []
    if permissions == "write-all":
        problems.append("permissions: write-all grants every write scope")
        return problems
    if isinstance(permissions, str):
        return problems
    if not isinstance(permissions, dict):
        problems.append("permissions block is not a mapping of scopes")
        return problems
    risky = {"contents", "packages", "id-token", "actions", "security-events", "attestations"}
    for scope, value in permissions.items():
        if str(value) != "write":
            continue
        if top_level and scope in risky:
            problems.append(
                f"top-level permissions grant {scope}: write; move write access into the single job that needs it")
    return problems


def _has_write_scope(top_permissions: Any, jobs: dict[str, Any]) -> bool:
    def is_write(block: Any) -> bool:
        if block == "write-all":
            return True
        return isinstance(block, dict) and any(str(v) == "write" for v in block.values())

    if is_write(top_permissions):
        return True
    return any(is_write(job.get("permissions")) for job in jobs.values() if isinstance(job, dict))


# ---------------------------------------------------------------------------
# Check: npm / JavaScript dependencies
# ---------------------------------------------------------------------------

def check_npm(report: Report, policy: dict[str, Any], root: Path = REPO_ROOT) -> None:
    trusted = set(policy.get("trusted_npm_registries", ["https://registry.npmjs.org/"]))
    lifecycle_allow = policy.get("dependency_lifecycle_allowlist", {})
    checked = 0
    for directory in ACTIVE_NPM_DIRS:
        base = root / directory
        manifest = base / "package.json"
        lockfile = base / "package-lock.json"
        if not manifest.is_file():
            continue
        checked += 1
        relative_dir = directory if directory != "." else "."
        if not lockfile.is_file():
            report.add("NPM001", "error", f"{relative_dir}/package.json",
                       "active package manifest has no committed lockfile; installs are not deterministic",
                       "npm")
            continue
        try:
            lock = json.loads(lockfile.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            report.add("NPM001", "error", f"{relative_dir}/package-lock.json",
                       f"lockfile is unreadable: {exc}", "npm")
            continue
        lock_version = lock.get("lockfileVersion")
        if isinstance(lock_version, int) and lock_version < 2:
            report.add("NPM005", "warning", f"{relative_dir}/package-lock.json",
                       f"lockfileVersion {lock_version} lacks integrity metadata (npm ci requires >=2)", "npm")
        packages = lock.get("packages")
        if not isinstance(packages, dict):
            report.add("NPM005", "warning", f"{relative_dir}/package-lock.json",
                       "lockfile has no 'packages' map; dependency provenance cannot be verified", "npm")
            packages = {}
        for path_key, meta in packages.items():
            if not isinstance(meta, dict):
                continue
            package_name = meta.get("name") or path_key.split("node_modules/")[-1]
            if not package_name:
                continue
            resolved = str(meta.get("resolved", "") or "")
            if resolved:
                if resolved.startswith("git") or (resolved.startswith("http") and "registry.npmjs.org" not in resolved):
                    if "registry.npmjs.org" not in resolved and not any(resolved.startswith(t) for t in trusted):
                        report.add("NPM003", "error", f"{relative_dir}/package-lock.json",
                                   f"{package_name} resolves from an unapproved source: {resolved[:100]}", "npm")
                if not meta.get("integrity") and resolved.startswith("http"):
                    report.add("NPM006", "warning", f"{relative_dir}/package-lock.json",
                               f"{package_name} has no integrity hash in the lockfile", "npm")
            if meta.get("hasInstallScript") and package_name not in lifecycle_allow:
                report.add("NPM004", "error", f"{relative_dir}/package-lock.json",
                           f"{package_name}@{meta.get('version')} runs an install script and is not on the "
                           "reviewed lifecycle allowlist", "npm")
        try:
            manifest_data = json.loads(manifest.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            manifest_data = {}
        for field_name in ("dependencies", "devDependencies", "optionalDependencies"):
            for dependency, spec in (manifest_data.get(field_name) or {}).items():
                if isinstance(spec, str) and re.match(r"^(?:https?:|git(?:\+|@|:)|file:|link:)", spec):
                    report.add("NPM003", "error", f"{relative_dir}/package.json",
                               f"{dependency} is declared from a non-registry source: {spec[:80]}", "npm")
                elif isinstance(spec, str) and spec.startswith(("^", "~", "*", ">=")):
                    report.add("NPM007", "info", f"{relative_dir}/package.json",
                               f"{dependency} uses a floating range {spec!r}; the lockfile pins the actual version",
                               "npm")
        report.checks[f"npm/{relative_dir}"] = f"lockfile reviewed ({len(packages)} entries)"
    if checked == 0:
        report.checks["npm"] = "no active npm manifests found"


# ---------------------------------------------------------------------------
# Check: Python dependencies
# ---------------------------------------------------------------------------

def check_python(report: Report, policy: dict[str, Any], root: Path = REPO_ROOT) -> None:
    trusted = [t.rstrip("/") for t in policy.get("trusted_pypi_indexes", ["https://pypi.org/simple"])]
    files: list[Path] = []
    for pattern in ("requirements*.txt", "requirements/*.txt", "*/*/requirements*.txt",
                    "*/requirements/*.txt", "*/requirements.txt"):
        files.extend(sorted(root.glob(pattern)))
    files = sorted({p for p in files if p.is_file() and not _is_vendored(p.relative_to(root).as_posix())})
    unpinned_total = 0
    for path in files:
        relative = path.relative_to(root).as_posix()
        unpinned = 0
        for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
            line = raw.split("#", 1)[0].strip()
            if not line:
                continue
            lowered = line.lower()
            if "--extra-index-url" in lowered or "--index-url" in lowered or "-i " in lowered:
                if not any(token in lowered for token in trusted):
                    report.add("PY001", "error", relative,
                               f"untrusted package index: {line[:100]}", "python")
            if "--trusted-host" in lowered:
                report.add("PY001", "warning", relative,
                           f"TLS verification disabled for an index: {line[:100]}", "python")
            if re.match(r"^(-e|--editable)\b", line) or re.match(r"^[A-Za-z0-9_.\-\[\]]+\s*@\s*(https?|git|file)", line):
                report.add("PY002", "error", relative,
                           f"dependency is installed from a URL/VCS/editable path: {line[:100]}", "python")
            if line.startswith(("git+", "http://", "https://", "file:")):
                report.add("PY002", "error", relative,
                           f"dependency is installed from a URL: {line[:100]}", "python")
            if line.startswith("-r ") or line.startswith("--requirement"):
                target = (path.parent / line.split(None, 1)[1]).resolve()
                if not target.exists():
                    report.add("PY005", "error", relative,
                               f"referenced requirements file is missing: {line}", "python")
                continue
            if line.startswith("-"):
                continue
            if "==" not in line:
                unpinned += 1
        unpinned_total += unpinned
        if unpinned:
            report.add("PY003", "warning", relative,
                       f"{unpinned} requirement(s) are not exactly pinned; builds are not reproducible",
                       "python")
        report.checks[f"python/{relative}"] = "reviewed"
    for path in sorted(root.glob("*/pyproject.toml")) + [root / "pyproject.toml"]:
        if not path.is_file() or _is_vendored(path.relative_to(root).as_posix()):
            continue
        relative = path.relative_to(root).as_posix()
        text = path.read_text(encoding="utf-8", errors="replace")
        for match in re.finditer(r"^\s*(?:extra-)?index-url\s*=\s*[\"']([^\"']+)", text, re.M):
            if not any(token in match.group(1) for token in trusted):
                report.add("PY001", "error", relative,
                           f"untrusted package index: {match.group(1)}", "python")
        report.checks[f"python/{relative}"] = "reviewed"
    if not files:
        report.checks.setdefault("python", "no requirements files found")
    report.checks["python/pins"] = f"{unpinned_total} unpinned entries across {len(files)} files"


# ---------------------------------------------------------------------------
# Check: Electron hardening
# ---------------------------------------------------------------------------

def check_electron(report: Report, policy: dict[str, Any], root: Path = REPO_ROOT) -> None:
    policy_electron = policy.get("electron", {})
    targets = {
        "main.cjs": "main",
        "preload.cjs": "preload",
        "scripts/run-desktop.mjs": "launcher",
        "scripts/desktop-dev.mjs": "launcher",
    }
    reviewed = 0
    for relative, kind in targets.items():
        path = root / relative
        if not path.is_file():
            continue
        reviewed += 1
        text = _read_text(path, 4 * sec.MB)
        for rule, severity, message in sec.review_electron_config(text):
            report.add(rule, severity, relative, message, "electron")
        # Navigation policy and permission handlers are main-process concerns;
        # they are only required in the file that creates the window.
        if kind == "main":
            if re.search(r"setNavigationPolicy|setWindowOpenHandler", text) is None:
                report.add("EL009", "error", relative,
                           "no explicit navigation policy / window-open handler; "
                           "restrict navigation and new windows", "electron")
            if re.search(r"setPermissionRequestHandler|setPermissionHandler", text) is None:
                report.add("EL010", "error", relative,
                           "no permission request handler; renderer permission prompts are not gated",
                           "electron")
        report.checks[f"electron/{relative}"] = f"reviewed ({kind})"

    # IPC sender validation + typed schema usage in main process
    main_path = root / "main.cjs"
    if main_path.is_file():
        text = _read_text(main_path, 4 * sec.MB)
        if "webContents" in text and "getURL" in text and "validateMessage" not in text:
            # The main process may load a dev URL; ensure it is loopback-only.
            if re.search(r"ELECTRON_RENDERER_URL", text) and not re.search(r"127\.0\.0\.1|localhost", text):
                report.add("EL011", "warning", "main.cjs",
                           "dev renderer URL is not restricted to loopback", "electron")
        if "ipcMain.handle" in text and "event.senderFrame" not in text and "validateIpc" not in text:
            report.add("EL012", "warning", "main.cjs",
                       "IPC handlers do not show explicit sender validation; confirm only the "
                       "bundled renderer can call privileged channels", "electron")
    if reviewed == 0:
        report.checks["electron"] = "no Electron files found"


# ---------------------------------------------------------------------------
# Check: IPC typed schemas
# ---------------------------------------------------------------------------

def check_ipc_schemas(report: Report, policy: dict[str, Any], root: Path = REPO_ROOT) -> None:
    schema_dir = root / "security" / "ipc-schemas"
    if not schema_dir.is_dir():
        report.add("IPC001", "error", "security/ipc-schemas/",
                   "IPC schema directory is missing; typed IPC validation is not configured", "ipc")
        return
    schemas = sorted(p for p in schema_dir.iterdir() if p.suffix == ".json")
    if not schemas:
        report.add("IPC001", "error", "security/ipc-schemas/",
                   "no IPC schemas defined; typed IPC message validation is not configured", "ipc")
        return
    required_channels = {
        "engineering-ask.schema.json": "engineering:ask",
        "knowledge-export.schema.json": "knowledge:export",
    }
    present = set()
    for path in schemas:
        relative = path.relative_to(root).as_posix()
        try:
            schema = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            report.add("IPC003", "error", relative, f"schema is not valid JSON: {exc}", "ipc")
            continue
        if not isinstance(schema, dict) or schema.get("type") != "object":
            report.add("IPC003", "error", relative, "schema root must be an object type", "ipc")
            continue
        if schema.get("additionalProperties") is not False:
            report.add("IPC004", "warning", relative,
                       "schema allows additional properties; injected fields could be forwarded", "ipc")
        present.add(path.name)
    for filename, channel in required_channels.items():
        if filename not in present:
            report.add("IPC002", "error", f"security/ipc-schemas/{filename}",
                       f"required schema for IPC channel {channel!r} is missing", "ipc")
    report.checks["ipc"] = f"{len(schemas)} schema(s) reviewed"


# ---------------------------------------------------------------------------
# Check: AI / model security + command execution gate
# ---------------------------------------------------------------------------

def check_ai_model(report: Report, policy: dict[str, Any], root: Path = REPO_ROOT) -> None:
    # 1. szm_ai/security.py policy module must exist and enforce safe defaults.
    sec_mod = root / "szm_ai" / "security.py"
    if not sec_mod.is_file():
        report.add("AI001", "error", "szm_ai/security.py",
                   "AI/model security policy module is missing; model acquisition and tool "
                   "permissions are not enforced", "ai-model")
    else:
        text = _read_text(sec_mod, 4 * sec.MB)
        # The default must be an explicit False assignment, not merely mentioned.
        if not re.search(r"TRUST_REMOTE_CODE_DEFAULT\s*=\s*False|trust_remote_code\s*[:=]\s*False", text):
            report.add("AI002", "error", "szm_ai/security.py",
                       "trust_remote_code default is not explicitly disabled", "ai-model")
        report.checks["ai-model/szm_ai.security"] = "reviewed"

    # 2. The legacy LegendaryAI task executor must use the capability gate, not shell=True.
    executor = root / "LegendaryAI_Assistant" / "executor" / "task_runner.py"
    if executor.is_file():
        text = _read_text(executor, 4 * sec.MB)
        if re.search(r"shell\s*=\s*True", text):
            report.add("AI003", "error", "LegendaryAI_Assistant/executor/task_runner.py",
                       "task executor runs commands through a shell; untrusted input can inject "
                       "arbitrary commands. Use the capability gate (szm_security.review_command)",
                       "ai-model")
        if "review_command" not in text and "capability" not in text.lower():
            report.add("AI004", "error", "LegendaryAI_Assistant/executor/task_runner.py",
                       "task executor does not reference the capability gate; child-process "
                       "requests are not validated against an allowlist", "ai-model")
        report.checks["ai-model/executor"] = "reviewed"

    # 3. Model template + registry tooling present.
    if not (root / "security" / "models" / "template.json").is_file():
        report.add("AI005", "error", "security/models/template.json",
                   "model acquisition template is missing", "ai-model")
    if not (root / "scripts" / "security" / "model_registry.py").is_file():
        report.add("AI006", "error", "scripts/security/model_registry.py",
                   "model registry/sealing tool is missing; model integrity cannot be verified", "ai-model")

    # 4. False-release prevention controls must remain in the assembly.
    assembly = root / "szm_ai" / "assembly.py"
    if assembly.is_file():
        text = _read_text(assembly, 4 * sec.MB)
        if "InspectionPart" not in text:
            report.add("AI007", "error", "szm_ai/assembly.py",
                       "inspection/false-release prevention part is not present in the assembly", "ai-model")
        report.checks["ai-model/assembly"] = "reviewed"


# ---------------------------------------------------------------------------
# Check: agent / MCP configuration
# ---------------------------------------------------------------------------

AGENT_CONFIG_GLOBS = (
    ".claude/settings.json", ".claude/settings.local.json", ".opencode.json",
    ".codex/config.toml", ".mcp.json", ".cursor/mcp.json",
)

DEFAULT_HOOK_ALLOW = (
    "git", "echo", "printf", "python", "python3", "test", "grep", "rg", "sed", "true",
    "cd", "pwd", "cat", "ls", "head", "tail", "wc",
)
DEFAULT_HOOK_DENY = (
    "curl", "wget", "nc", "ncat", "socat", "eval", "node", "npm", "npx", "pip",
    "pip3", "ssh", "scp", "base64", "openssl", "chmod", "sudo", "rm", "dd",
)
MCP_COMMAND_ALLOWLIST = ("code-review-graph", "npx -y @modelcontextprotocol/", "uvx ")


def _iter_hook_commands(data: Any) -> Iterable[str]:
    def walk(node: Any) -> Iterable[str]:
        if isinstance(node, dict):
            for key, value in node.items():
                if key == "command" and isinstance(value, str):
                    yield value
                else:
                    yield from walk(value)
        elif isinstance(node, list):
            for item in node:
                yield from walk(item)

    hooks = data.get("hooks") if isinstance(data, dict) else None
    if hooks:
        yield from walk(hooks)


def check_agent_config(report: Report, policy: dict[str, Any], root: Path = REPO_ROOT) -> None:
    agent_policy = policy.get("agent") or {}
    hook_allow = agent_policy.get("hook_command_allowlist") or DEFAULT_HOOK_ALLOW
    hook_deny = agent_policy.get("hook_command_denylist") or DEFAULT_HOOK_DENY
    for relative in AGENT_CONFIG_GLOBS:
        path = root / relative
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        for rule, description in sec.scan_text_for_secrets(text):
            report.add(rule, "error", relative,
                       f"agent configuration contains a credential-like value ({description})", "agent")
        if relative.endswith(".json"):
            try:
                data = json.loads(text)
            except json.JSONDecodeError as exc:
                report.add("AG003", "warning", relative, f"agent config is not valid JSON: {exc}", "agent")
                continue
            for command in _iter_hook_commands(data):
                if not command.strip():
                    continue
                for problem in sec.review_command(command, hook_allow, hook_deny):
                    report.add("AG001", "error", relative,
                               f"{problem} (command: {command[:120]!r})", "agent")
            for server, config in (data.get("mcpServers") or {}).items():
                if not isinstance(config, dict):
                    continue
                command = str(config.get("command", ""))
                if command and not any(command.startswith(prefix) or command.startswith("/usr")
                                       for prefix in MCP_COMMAND_ALLOWLIST):
                    report.add("AG002", "warning", relative,
                               f"MCP server {server!r} launches an unreviewed command: {command[:80]!r}",
                               "agent")
                raw_args = config.get("args") or []
                args = " ".join(raw_args) if isinstance(raw_args, list) else str(raw_args)
                if re.search(r"(?:^|\s)(?:-y|--yes)\s+\S+@latest", args):
                    report.add("AG002", "warning", relative,
                               f"MCP server {server!r} installs an unpinned package at runtime", "agent")
            report.checks[f"agent/{relative}"] = "reviewed"
    if not any((root / rel).is_file() for rel in AGENT_CONFIG_GLOBS):
        report.checks["agent"] = "no agent configuration files found"


# ---------------------------------------------------------------------------
# Check: secrets in tracked files
# ---------------------------------------------------------------------------

def _load_secret_allowlist() -> list[dict[str, Any]]:
    if not SECRET_ALLOWLIST.is_file():
        return []
    try:
        data = json.loads(SECRET_ALLOWLIST.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return []
    entries = data.get("allow") if isinstance(data, dict) else data
    return entries if isinstance(entries, list) else []


def check_secrets(report: Report, policy: dict[str, Any], root: Path = REPO_ROOT) -> None:
    allowlist = _load_secret_allowlist()
    today = date.today()
    active_allow: list[dict[str, Any]] = []
    for entry in allowlist:
        path_glob = str(entry.get("path", ""))
        review_by = str(entry.get("review_by", ""))
        try:
            expiry = date.fromisoformat(review_by)
        except ValueError:
            report.add("SEC004", "error", "security/secret-allowlist.json",
                       f"allowlist entry for {path_glob!r} has no valid review_by date", "secrets")
            continue
        if expiry < today:
            report.add("SEC003", "error", "security/secret-allowlist.json",
                       f"secret-scan allowlist entry for {path_glob!r} expired on {review_by}", "secrets")
            continue
        active_allow.append(entry)

    scanned = 0
    for relative in iter_tracked_files(root):
        if _is_vendored(relative):
            continue
        if relative.endswith(TEXT_SKIP_SUFFIXES) or relative.endswith(".lock"):
            continue
        path = root / relative
        try:
            if path.stat().st_size > 2 * sec.MB:
                continue
        except OSError:
            continue
        text = _read_text(path, 2 * sec.MB)
        if not text:
            continue
        scanned += 1
        matches = sec.scan_text_for_secrets(text)
        if not matches:
            continue
        allowed_rules = {
            str(entry.get("rule"))
            for entry in active_allow
            if fnmatch.fnmatch(relative, str(entry.get("path", "")))
        }
        allow_all_rules = "*" in allowed_rules
        for rule, description in matches:
            if rule in allowed_rules or allow_all_rules:
                report.add("SEC002", "info", relative,
                           f"{description} is allowlisted as a synthetic fixture ({rule})", "secrets")
            else:
                report.add(rule, "error", relative,
                           f"possible credential material ({description}); rotate the value and never commit it",
                           "secrets")
    report.checks["secrets"] = f"{scanned} tracked text files scanned"


# ---------------------------------------------------------------------------
# Check: Shai-Hulud and related campaign indicators
# ---------------------------------------------------------------------------

def check_shai_hulud(report: Report, policy: dict[str, Any], root: Path = REPO_ROOT) -> None:
    intel = policy.get("shai_hulud", {})
    affected_versions = {tuple(pair) for pair in intel.get("affected_versions", [])}
    namespaces = tuple(intel.get("affected_namespaces", []))
    watch = tuple(intel.get("watch_namespaces", []))
    ignored = tuple(intel.get("ignored_paths", []))
    verified_on = intel.get("verified_on", "unknown")

    matches = 0
    reviewed = 0

    for lockfile in sorted(root.rglob("package-lock.json")):
        relative = lockfile.relative_to(root).as_posix()
        if relative.startswith(ignored):
            continue
        try:
            lock = json.loads(lockfile.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            report.add("SCH005", "warning", relative, "lockfile could not be parsed for indicator matching",
                       "supply-chain")
            continue
        reviewed += 1
        packages = lock.get("packages") or {}
        for path_key, meta in packages.items():
            if not isinstance(meta, dict):
                continue
            name = meta.get("name") or path_key.split("node_modules/")[-1]
            version = str(meta.get("version", ""))
            if (name, version) in affected_versions:
                matches += 1
                report.add("SCH001", "error", relative,
                           f"Shai-Hulud/CHAINDROP affected version present: {name}@{version} "
                           f"(intel verified {verified_on})", "supply-chain")
            elif name.startswith(namespaces):
                matches += 1
                report.add("SCH001", "error", relative,
                           f"package from a compromised namespace: {name}@{version}", "supply-chain")
            elif name.startswith(watch):
                report.add("SCH004", "info", relative,
                           f"watch-list namespace {name}@{version}: verify provenance before the next install",
                           "supply-chain")
            resolved = str(meta.get("resolved", ""))
            if resolved.startswith("git") or ("codeload" in resolved) or ("git+" in resolved):
                report.add("SCH006", "error", relative,
                           f"{name} installs from a git source, matching the campaign's fork-based delivery: "
                           f"{resolved[:100]}", "supply-chain")

    persistence = intel.get("persistence_filenames", [])
    for relative in iter_tracked_files(root):
        if relative.startswith(ignored):
            continue
        base = relative.rsplit("/", 1)[-1]
        if base in persistence:
            report.add("SCH002", "error", relative,
                       f"file name matches a Shai-Hulud persistence indicator: {base}", "supply-chain")
        if relative in (".claude/setup.mjs", ".claude/router_runtime.js"):
            report.add("SCH002", "error", relative,
                       "file path matches a known AI-agent persistence indicator", "supply-chain")

    indicators = intel.get("network_indicators", [])
    intel_files = ("security/", "docs/security/", "tests/security/")
    for relative in iter_tracked_files(root):
        if relative.startswith(ignored) or relative.endswith(TEXT_SKIP_SUFFIXES):
            continue
        if relative.startswith(intel_files):
            continue
        if not (relative.startswith(("scripts/", ".github/")) or relative.endswith((".sh", ".yml", ".yaml", ".json"))):
            continue
        text = _read_text(root / relative, 512 * 1024)
        for indicator in indicators:
            if indicator in text:
                report.add("SCH003", "error", relative,
                           f"network indicator {indicator!r} appears in repository automation", "supply-chain")

    if matches == 0:
        report.checks["shai-hulud"] = (
            f"no matching evidence in {reviewed} active lockfiles (intel {verified_on}); "
            "absence of indicators is not proof of safety")
    else:
        report.checks["shai-hulud"] = f"{matches} indicator match(es) require incident response"


# ---------------------------------------------------------------------------
# Check: local service exposure / desktop boundary
# ---------------------------------------------------------------------------

def check_local_services(report: Report, policy: dict[str, Any], root: Path = REPO_ROOT) -> None:
    targets = {
        "szm_ai/desktop_bridge.py": ("ThreadingHTTPServer", "0.0.0.0"),
    }
    for relative, (needle_a, needle_b) in targets.items():
        path = root / relative
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        if needle_a not in text:
            continue
        if re.search(r'["\']0\.0\.0\.0["\']', text):
            report.add("SRV003", "warning", relative,
                       "service binds all interfaces by default; prefer 127.0.0.1 with an explicit override",
                       "local-service")
        report.checks.setdefault("local-services", "reviewed")
    if not report.checks.get("local-services"):
        report.checks["local-services"] = "no local service files found"


# ---------------------------------------------------------------------------
# Check: exceptions register
# ---------------------------------------------------------------------------

def check_exceptions(report: Report, policy: dict[str, Any], root: Path = REPO_ROOT) -> None:
    today = date.today()
    entries: list[dict[str, Any]] = []
    if EXCEPTIONS_REGISTER.is_file():
        try:
            data = json.loads(EXCEPTIONS_REGISTER.read_text(encoding="utf-8"))
            entries = data.get("exceptions", []) if isinstance(data, dict) else []
        except json.JSONDecodeError as exc:
            report.add("EXC003", "error", "security/exceptions.json", f"exception register is invalid JSON: {exc}",
                       "governance")
    for workflow_name, entry in (policy.get("workflow_exceptions") or {}).items():
        if not isinstance(entry, dict):
            continue
        entries.append({"path": f".github/workflows/{workflow_name}", "review_by": entry.get("review_by"),
                        "rule": ",".join(entry.get("rules", [])), "owner": entry.get("owner"),
                        "reason": entry.get("reason"), "source": "security-policy.json"})
    for entry in entries:
        review_by = str(entry.get("review_by", ""))
        where = str(entry.get("path") or entry.get("source") or "security/exceptions.json")
        try:
            expiry = date.fromisoformat(review_by)
        except ValueError:
            report.add("EXC002", "error", where, "exception has no valid review_by date", "governance")
            continue
        if not entry.get("owner") or not entry.get("reason"):
            report.add("EXC002", "error", where, "exception must record an owner and a reason", "governance")
        if expiry < today:
            report.add("EXC001", "error", where,
                       f"security exception expired on {review_by}; remediate or renew with owner approval",
                       "governance")
    report.checks["exceptions"] = f"{len(entries)} exception(s) reviewed"


# ---------------------------------------------------------------------------
# Orchestration
# ---------------------------------------------------------------------------

CHECKS = {
    "workflows": check_workflows,
    "npm": check_npm,
    "python": check_python,
    "electron": check_electron,
    "ipc": check_ipc_schemas,
    "ai-model": check_ai_model,
    "agent": check_agent_config,
    "secrets": check_secrets,
    "supply-chain": check_shai_hulud,
    "local-services": check_local_services,
    "governance": check_exceptions,
}


def run_checks(policy: dict[str, Any] | None = None, root: Path = REPO_ROOT,
               only: Sequence[str] | None = None) -> Report:
    policy = policy or load_policy()
    report = Report()
    selected = only or list(CHECKS)
    for name in selected:
        function = CHECKS.get(name)
        if function is None:
            report.unavailable.append(f"unknown check {name!r}")
            continue
        try:
            function(report, policy, root)
        except Exception as exc:  # pragma: no cover - defensive: a broken check must not hide others
            report.add("SYS001", "error", "scripts/security/security_check.py",
                       f"check {name!r} crashed: {type(exc).__name__}: {exc}", "tooling")
    return report


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _emit(payload: dict[str, Any]) -> None:
    print(json.dumps(payload, indent=2, sort_keys=False))


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="SZM_AI defensive security gate")
    parser.add_argument("--root", default=str(REPO_ROOT), help="repository root to scan")
    sub = parser.add_subparsers(dest="command")

    scan = sub.add_parser("scan", help="run repository security checks")
    scan.add_argument("--json", dest="json_out", help="write the JSON report here")
    scan.add_argument("--markdown", dest="markdown_out", help="write a Markdown report here")
    scan.add_argument("--fail-on", choices=["error", "warning", "none"], default="error")
    scan.add_argument("--check", action="append", choices=sorted(CHECKS), help="limit to these checks")
    scan.add_argument("--quiet", action="store_true")

    shai = sub.add_parser("shai-hulud", help="indicator comparison only")
    shai.add_argument("--json-out")

    archive = sub.add_parser("inspect-archive", help="inspect a zip/tar without extracting")
    archive.add_argument("path")

    project = sub.add_parser("inspect-project", help="validate an SZM project file or bundle")
    project.add_argument("path")

    model = sub.add_parser("inspect-model", help="validate a model artefact")
    model.add_argument("path")

    ipc = sub.add_parser("validate-ipc", help="validate a JSON message against a schema")
    ipc.add_argument("schema")
    ipc.add_argument("message")
    ipc.add_argument("--max-bytes", type=int, default=64 * 1024)

    manifest_write = sub.add_parser("write-manifest", help="write an artefact manifest")
    manifest_write.add_argument("directory")
    manifest_write.add_argument("output")

    manifest_verify = sub.add_parser("verify-manifest", help="verify artefacts against a manifest")
    manifest_verify.add_argument("manifest")
    manifest_verify.add_argument("directory")

    args = parser.parse_args(argv)
    if not args.command:
        parser.print_help()
        return 2
    root = Path(args.root)

    if args.command == "scan":
        report = run_checks(root=root, only=args.check)
        payload = report.as_dict()
        if args.json_out:
            Path(args.json_out).write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        if args.markdown_out:
            Path(args.markdown_out).write_text(report.to_markdown(), encoding="utf-8")
        if not args.quiet:
            print(report.to_markdown())
        threshold = {"error": 2, "warning": 1, "none": 99}[args.fail_on]
        worst = max((SEVERITY_ORDER[f.severity] for f in report.findings), default=0)
        return 1 if worst >= threshold else 0

    if args.command == "shai-hulud":
        report = run_checks(root=root, only=["supply-chain"])
        payload = report.as_dict()
        if args.json_out:
            Path(args.json_out).write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        _emit(payload)
        return 1 if report.count("error") else 0

    if args.command == "inspect-archive":
        result = sec.inspect_archive(root / args.path if not Path(args.path).is_absolute() else args.path)
        _emit(result.as_dict())
        return 0 if result.verdict == "accepted" else 1

    if args.command == "inspect-project":
        result = sec.inspect_project_bundle(root / args.path if not Path(args.path).is_absolute() else args.path)
        _emit(result.as_dict())
        return 0 if result.verdict == "accepted" else 1

    if args.command == "inspect-model":
        result = sec.inspect_model_file(root / args.path if not Path(args.path).is_absolute() else args.path)
        _emit(result.as_dict())
        return 0 if result.verdict == "accepted" else 1

    if args.command == "validate-ipc":
        schema = json.loads(Path(args.schema).read_text(encoding="utf-8"))
        raw = Path(args.message).read_bytes()
        try:
            instance = sec.load_bounded_json(raw, max_bytes=args.max_bytes)
        except (ValueError, json.JSONDecodeError) as exc:
            _emit({"verdict": "rejected", "errors": [str(exc)]})
            return 1
        errors = sec.validate_message(instance, schema)
        _emit({"verdict": "accepted" if not errors else "rejected", "errors": errors})
        return 0 if not errors else 1

    if args.command == "write-manifest":
        manifest = sec.write_manifest(args.directory, args.output)
        _emit({"manifest": str(args.output), "files": len(manifest["files"])})
        return 0

    if args.command == "verify-manifest":
        problems = sec.verify_manifest(args.manifest, args.directory)
        _emit({"verdict": "accepted" if not problems else "rejected", "problems": problems})
        return 0 if not problems else 1

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
