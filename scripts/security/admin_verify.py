#!/usr/bin/env python3
"""Read-only administrator verification of ecosystem GitHub protections.

Reports whether the necessary repository-level protections are *actually active*
on GitHub for SZM_AI and SZM Forge, using only read-only ``gh api`` calls. It
never changes settings, revokes credentials, publishes releases or alters access
controls. Any check that cannot be read (missing ``gh``, no auth, no read
access, endpoint unavailable) is reported as ``unavailable`` — never as a pass
and never as a fail.

The output distinguishes:
- ``active``      : the protection is enabled and observed on GitHub
- ``inactive``    : the protection is absent / disabled on GitHub
- ``unavailable`` : could not be read (requires owner action to verify)
- ``not_applicable``: the endpoint does not exist for this repository

Usage::

    python3 scripts/security/admin_verify.py
    python3 scripts/security/admin_verify.py --json report.json
    python3 scripts/security/admin_verify.py --repos Enigmaticzain/SZM_AI,Enigmaticzain/szm_forge

This tool reports state only. Enabling protections is an owner decision; exact
configuration instructions are in ``docs/security/ADMIN_SETUP_CHECKLIST.md``.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Sequence

DEFAULT_REPOS = ["Enigmaticzain/SZM_AI", "Enigmaticzain/szm_forge"]

#: Required status checks the security gate should enforce.
REQUIRED_CHECKS = ("Security gate / repository security policy",
                   "Security gate / security regression tests")


@dataclass
class CheckResult:
    name: str
    state: str  # active | inactive | unavailable | not_applicable
    detail: str = ""

    def as_dict(self) -> dict[str, str]:
        return {"name": self.name, "state": self.state, "detail": self.detail}


@dataclass
class RepoReport:
    repo: str
    checks: list[CheckResult] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "repo": self.repo,
            "checks": [c.as_dict() for c in self.checks],
            "errors": self.errors,
        }


def _gh_available() -> bool:
    return shutil.which("gh") is not None


def _gh_api(path: str, repo: str, *, jq: str | None = None) -> Any:
    """Run a read-only ``gh api`` call. Returns parsed JSON or raises."""
    url = path.format(repo=repo)
    cmd = ["gh", "api", url, "--jq", jq or "."]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    except (subprocess.SubprocessError, OSError) as exc:
        raise RuntimeError(f"gh api failed to run: {exc}") from exc
    if result.returncode != 0:
        detail = (result.stderr or result.stdout).strip().splitlines()
        raise RuntimeError(detail[-1] if detail else f"gh api {url} failed ({result.returncode})")
    raw = result.stdout.strip()
    if not raw or raw == "null":
        return None
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return raw


def _protection_error_state(exc) -> str:
    """A 403 / not-accessible error means we cannot read the setting (unavailable);
    a 404 means no protection is configured (inactive)."""
    text = str(exc)
    if "403" in text or "not accessible" in text or "401" in text:
        return "unavailable"
    return "inactive"


def _check_branch_protection(repo: str, report: RepoReport) -> None:
    """Branch protection for the default branch."""
    # Resolve the default branch first.
    try:
        default_branch = _gh_api("/repos/{repo}", repo, jq=".default_branch")
    except RuntimeError as exc:
        report.checks.append(CheckResult("default branch protection", "unavailable", str(exc)))
        return
    if not default_branch:
        report.checks.append(CheckResult("default branch protection", "unavailable", "could not read default branch"))
        return
    # GET /repos/{repo}/branches/{branch}/protection — requires admin to read.
    # A 403/404 means unavailable or no protection.
    try:
        protection = _gh_api(f"/repos/{{repo}}/branches/{default_branch}/protection", repo)
    except RuntimeError as exc:
        # 404 => no branch protection configured.
        state = _protection_error_state(exc)
        if state == "unavailable":
            detail = "could not read protection (requires admin access)"
        else:
            detail = f"no protection ruleset on {default_branch}"
        report.checks.append(CheckResult("default branch protection", state,
                                         f"{detail} ({_short(exc)}"))
        return
    if not protection:
        report.checks.append(CheckResult("default branch protection", "inactive",
                                         f"no protection ruleset on {default_branch}"))
        return
    required = protection.get("required_status_checks") or {}
    enforcement = required.get("enforcement_level", "not_enforced")
    report.checks.append(CheckResult(
        "default branch protection", "active",
        f"protection on {default_branch} (enforcement_level={enforcement})"))


def _check_required_checks(repo: str, report: RepoReport) -> None:
    """Required status checks match the security gate."""
    try:
        default_branch = _gh_api("/repos/{repo}", repo, jq=".default_branch")
        protection = _gh_api(f"/repos/{{repo}}/branches/{default_branch}/protection", repo)
    except RuntimeError as exc:
        report.checks.append(CheckResult("required status checks", "unavailable", str(exc)))
        return
    if not protection:
        report.checks.append(CheckResult("required status checks", "inactive",
                                         "no branch protection; required checks cannot be enforced"))
        return
    required = protection.get("required_status_checks") or {}
    names = required.get("contexts") or []
    enforcement = required.get("enforcement_level", "not_enforced")
    if enforcement == "not_enforced":
        report.checks.append(CheckResult("required status checks", "inactive",
                                         "required checks are configured but not enforced"))
        return
    missing = [c for c in REQUIRED_CHECKS if c not in names]
    if missing:
        report.checks.append(CheckResult("required status checks", "inactive",
                                         f"enforced but missing: {', '.join(missing)}"))
    else:
        report.checks.append(CheckResult("required status checks", "active",
                                         f"enforced; all {len(REQUIRED_CHECKS)} security gate checks required"))


def _check_rulesets(repo: str, report: RepoReport) -> None:
    """Repository rulesets (modern branch protection)."""
    try:
        rulesets = _gh_api("/repos/{repo}/rulesets", repo, jq="length")
    except RuntimeError as exc:
        # Older repos or insufficient permissions.
        report.checks.append(CheckResult("repository rulesets", "unavailable", str(exc)))
        return
    if rulesets is None:
        report.checks.append(CheckResult("repository rulesets", "not_applicable",
                                         "rulesets endpoint returned no data"))
        return
    count = int(rulesets) if isinstance(rulesets, (int, str)) else 0
    if count and count > 0:
        report.checks.append(CheckResult("repository rulesets", "active", f"{count} ruleset(s) active"))
    else:
        report.checks.append(CheckResult("repository rulesets", "inactive", "no active rulesets"))


def _check_secret_scanning(repo: str, report: RepoReport) -> None:
    """Push protection / secret scanning."""
    try:
        data = _gh_api("/repos/{repo}/secret-scanning", repo)
    except RuntimeError as exc:
        text = str(exc)
        if "404" in text or "Not Found" in text:
            report.checks.append(CheckResult("secret scanning", "inactive",
                                             "secret scanning endpoint not found; feature not enabled"))
        else:
            report.checks.append(CheckResult("secret scanning", "unavailable", str(exc)))
        return
    if not data:
        report.checks.append(CheckResult("secret scanning", "inactive", "secret scanning not enabled"))
        return
    enabled = bool(data.get("push_protection_enabled") or data)
    report.checks.append(CheckResult("secret scanning", "active" if enabled else "inactive",
                                     "enabled" if enabled else "not enabled"))


def _check_actions_permissions(repo: str, report: RepoReport) -> None:
    """Actions permissions (least-privilege)."""
    try:
        data = _gh_api("/repos/{repo}/actions/permissions", repo)
    except RuntimeError as exc:
        report.checks.append(CheckResult("actions permissions", "unavailable", str(exc)))
        return
    if not data:
        report.checks.append(CheckResult("actions permissions", "inactive", "no actions permissions configured"))
        return
    allowed = data.get("allowed_actions", "all")
    if allowed == "all":
        report.checks.append(CheckResult("actions permissions", "inactive",
                                         "repository allows all actions (not least-privilege)"))
    else:
        report.checks.append(CheckResult("actions permissions", "active",
                                         f"restricted to allowlist ({allowed})"))


def _check_protected_releases(repo: str, report: RepoReport) -> None:
    """Protected releases / tag protection."""
    try:
        tags = _gh_api("/repos/{repo}/tags", repo, jq="length")
    except RuntimeError as exc:
        report.checks.append(CheckResult("protected releases", "unavailable", str(exc)))
        return
    # Tag protection is reported per-tag; we report presence of the capability.
    try:
        data = _gh_api("/repos/{repo}", repo, jq=".has_issues")
    except RuntimeError:
        data = None
    # There is no single "protected releases" boolean; report as available/inactive.
    if tags:
        report.checks.append(CheckResult("protected releases", "unavailable",
                                         "releases present; verify tag protection per release in settings"))
    else:
        report.checks.append(CheckResult("protected releases", "inactive",
                                         "no releases/tags to protect yet"))


def _check_review_requirements(repo: str, report: RepoReport) -> None:
    """Pull request review requirements."""
    try:
        data = _gh_api("/repos/{repo}/pulls", repo, jq="length")
    except RuntimeError as exc:
        report.checks.append(CheckResult("review requirements", "unavailable", str(exc)))
        return
    # Review requirements are part of branch protection; report combined.
    try:
        default_branch = _gh_api("/repos/{repo}", repo, jq=".default_branch")
        protection = _gh_api(f"/repos/{{repo}}/branches/{default_branch}/protection", repo)
    except RuntimeError:
        protection = None
    if protection:
        reviews = protection.get("required_pull_request_reviews")
        if reviews:
            count = reviews.get("required_approving_review_count", 0)
            report.checks.append(CheckResult("review requirements", "active",
                                             f"{count} approving review(s) required"))
        else:
            report.checks.append(CheckResult("review requirements", "inactive",
                                             "branch protection present but no review requirement"))
    else:
        report.checks.append(CheckResult("review requirements", "inactive",
                                         "no branch protection; review cannot be enforced"))


def verify_repo(repo: str) -> RepoReport:
    report = RepoReport(repo=repo)
    if not _gh_available():
        report.errors.append("gh CLI is not installed; administrator verification is unavailable")
        report.checks.append(CheckResult("gh CLI", "unavailable", "gh not installed"))
        return report
    # Probe auth/access with a minimal read.
    try:
        _gh_api("/repos/{repo}", repo, jq=".full_name")
    except RuntimeError as exc:
        report.errors.append(f"no read access or gh not authenticated for {repo}: {_short(exc)}")
        report.checks.append(CheckResult("repository access", "unavailable", _short(exc)))
        return report
    report.checks.append(CheckResult("repository access", "active", f"read access to {repo}"))

    _check_branch_protection(repo, report)
    _check_required_checks(repo, report)
    _check_rulesets(repo, report)
    _check_secret_scanning(repo, report)
    _check_actions_permissions(repo, report)
    _check_protected_releases(repo, report)
    _check_review_requirements(repo, report)
    return report


def _short(exc) -> str:
    text = str(exc)
    return text.splitlines()[0][:160] if text else "unknown"


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Read-only GitHub administrator verification")
    parser.add_argument("--repos", default=",".join(DEFAULT_REPOS),
                        help="comma-separated list of owner/repo to verify")
    parser.add_argument("--json", dest="json_out", help="write the JSON report here")
    args = parser.parse_args(argv)

    repos = [r.strip() for r in args.repos.split(",") if r.strip()]
    reports = [verify_repo(repo) for repo in repos]
    payload = {"generated_by": "scripts/security/admin_verify.py",
               "mode": "read-only",
               "repos": [r.as_dict() for r in reports]}

    if args.json_out:
        Path(args.json_out).write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")

    # Human-readable summary.
    print("# GitHub administrator verification (read-only)")
    print()
    any_inactive = False
    for report in reports:
        print(f"## {report.repo}")
        if report.errors:
            for error in report.errors:
                print(f"- ERROR: {error}")
        for check in report.checks:
            print(f"- [{check.state}] {check.name}: {check.detail}")
            if check.state == "inactive":
                any_inactive = True
        print()
    print("Legend: active = protection observed on GitHub; inactive = absent; "
          "unavailable = could not be read (owner action required); "
          "not_applicable = endpoint N/A.")
    print("This tool reports state only and never changes settings.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
