# Administrator setup checklist

Exact, reviewed configuration for the GitHub protections that are
**administrator-only**. These settings are **not** changed by the security
programme — they require the owner's explicit authorization. This document
gives the precise steps and reviewed automation so the owner can apply them.

Verify current state at any time with the read-only tool:

```bash
python3 scripts/security/admin_verify.py
python3 scripts/security/admin_verify.py --json admin-verify.json
```

It reports each protection as `active`, `inactive`, `unavailable` or
`not_applicable`. It never changes settings.

> **Current status (as of this review):** branch protection and required status
> enforcement are **inactive** on both `Enigmaticzain/SZM_AI` and
> `Enigmaticzain/szm_forge`. The steps below are the reviewed plan to activate
> them. No administrator settings were changed by this programme.

## 1. Branch protection (default branch)

**UI:** Settings → Branches → add a branch protection rule for `main`.

Or apply the reviewed automation config in
[`security/branch-protection/main-branch-protection.json`](../../security/branch-protection/main-branch-protection.json)
(GitHub REST `PUT /repos/{owner}/{repo}/branches/{branch}/protection` body).

Required settings:

- ✅ Require a pull request before merging.
- ✅ Require review from `@Enigmaticzain` (CODEOWNERS review for security
  surfaces).
- ✅ Require status checks to pass before merging:
  - `Security gate / repository security policy`
  - `Security gate / security regression tests`
- ✅ Include administrators (or not — owner decision).
- ✅ Restrict who can push to `main`.

## 2. Required status checks

The two required checks are produced by `.github/workflows/security-gate.yml`:

| Check name (job `name:`) | Purpose |
|---|---|
| `Repository security policy` | `security_check.py scan --fail-on error` |
| `Security regression tests` | `tests/security/` defensive fixtures |

Add both to the branch protection "Require status checks" list. The
`admin_verify.py` tool compares the enforced contexts against this list.

## 3. Repository rulesets (modern branch protection)

GitHub's modern rulesets API supersedes branch-protection rules for new repos.
The reviewed ruleset config is in
[`security/branch-protection/main-ruleset.json`](../../security/branch-protection/main-ruleset.json).

Apply via: Settings → Rules → Rulesets → New ruleset, or the rulesets API:
`POST /repos/{owner}/{repo}/rulesets` with the JSON body. The ruleset enforces:

- Restrict deletions.
- Require a pull request.
- Require the two security-gate status checks.
- Require CODEOWNERS review for `security/`, `.github/`, `main.cjs`,
  `szm_ai/security.py`, etc.

## 4. Secret scanning and push protection

**UI:** Settings → Code security and analysis → enable:

- ✅ Secret scanning
- ✅ Push protection

Or via API: `PUT /repos/{owner}/{repo}/secret-scanning` with
`{"push_protection_enabled": true}`. GitHub also offers **advanced security**
(CodeQL + secret scanning) for the repository; CodeQL is already run on
schedule by the workflow, but repository-level advanced security gives alerts.

## 5. Actions permissions (least privilege)

**UI:** Settings → Actions → General → Workflow permissions →
"Select the permissions granted to the GITHUB_TOKEN" → **Read repository
contents and packages permissions**.

Or via API: `PUT /repos/{owner}/{repo}/actions/permissions` with
`{"allowed_actions": "selected"}` and per-workflow `permissions:` blocks
(already declared in the workflows). The security gate rejects `write-all` and
top-level write scopes.

## 6. Protected releases / tag protection

**UI:** Settings → General → check "Prevent release and tag creation without
review" (or per-tag protection via the releases UI).

Releases should be signed (see [SECURE_BUILD_RELEASE.md](SECURE_BUILD_RELEASE.md))
and created from a protected `main` with the required checks passing.

## 7. Review requirements

Set within branch protection / rulesets:

- ✅ Require approving reviews: at least **1** (owner recommends **2** for
  security-critical surfaces).
- ✅ Dismiss stale reviews when new commits are pushed.
- ✅ Require review from CODEOWNERS where the CODEOWNERS file applies
  (`.github/CODEOWNERS` names `@Enigmaticzain` for security surfaces).

## 8. Private vulnerability reporting

**UI:** Settings → Code security and analysis → enable
"Private vulnerability reporting". This gives a private advisory channel
referenced in [SECURITY.md](../../SECURITY.md).

## 9. Verification after applying

Run the read-only verifier and confirm each protection reports `active`:

```bash
python3 scripts/security/admin_verify.py --repos Enigmaticzain/SZM_AI,Enigmaticzain/szm_forge
```

Expected: `default branch protection` = active, `required status checks` =
active, `secret scanning` = active, `actions permissions` = active,
`review requirements` = active.

## What this programme did NOT do

This programme did **not** change any administrator setting, revoke any
credential, publish any release, or alter any access control. It only provides
the reviewed configuration and the read-only verification tool. Activation
requires the owner's explicit authorization.
