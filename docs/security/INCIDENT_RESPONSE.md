# Incident response

What to do if you suspect a security incident in SZM_AI or the SZM Forge
ecosystem.

## Report privately first

Do **not** open a public issue or pull request with exploit details,
credentials, private logs or unpublished vulnerability information.

- Use GitHub private vulnerability reporting if enabled:
  <https://github.com/Enigmaticzain/SZM_AI/security/advisories/new>
- Otherwise contact the owner via the
  [GitHub profile](https://github.com/Enigmaticzain) and request a private
  disclosure channel.
- Do not include secrets in the first message.

## Steps

1. **Contain.** Stop the affected build, install or service. Do not delete
   evidence or attempt destructive cleanup.
2. **Identify scope.** Which component, revision, dependency or model is
   affected? What could the attacker have reached?
3. **Rotate credentials.** If a credential may have been exposed, rotate it
   immediately. Deleting a file or rewriting history does **not** revoke a
   token.
4. **Preserve evidence.** Keep logs, the affected lockfile/artifact and the
   reproduction steps in a private channel.
5. **Remediate in a reviewed PR.** Remove/replace the affected dependency,
   fix the boundary, add a regression test.
6. **Re-verify.** Run the security gate and the full test suite before
   merging.
7. **Disclose.** Coordinate disclosure timing with the maintainer; do not
   publish before a fix or an agreed response.

## Supply-chain incident (Shai-Hulud / CHAINDROP)

If `security_check.py shai-hulud` or the dependency diff reports a match:

1. Stop installing/building the affected tree.
2. Identify which lockfile and package matched (rule SCH001/SCH002/SCH003/SCH006).
3. Remove the affected package from the lockfile in a reviewed PR.
4. Rotate any credentials that may have been exposed.
5. Re-run the gate and tests.

Absence of an indicator match is not proof of safety; keep scanning.

## Do not

- Do not publish exploit details publicly before a fix.
- Do not attempt to "clean up" by rewriting history or deleting files instead of
  rotating credentials.
- Do not claim the system is secure after an incident until remediation is
  verified by tests.
