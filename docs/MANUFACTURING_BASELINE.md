# Engineering baseline and evidence custody

## Historical evidence gap

The requested local branch `verification/engineering-generalization` and short
commit `6910c8e` could not be recovered. The starting machine had no SZM_AI
checkout. Searches covered local worktrees and exports, task attachments, related
Page titles, the fetched history, refs and unreachable Git objects, and a GitHub
commit lookup (no matching commit). No original report, harness, frozen
references, cross-checks, ledger of 313 decisions, reproductions, security
receipts or combination runner was located. No assertion about their contents
or pass rate follows. Do not replace the missing artifacts with these controls.

If an owner supplies the old worktree or bundle, verify its full object ID
and custody in a separate private environment. Preserve the original tree
read-only, run its pinned harness there, and compare sanitized categories and
counts only. Keep acceptance material out of Git, training and implementation.
The implementation author cannot sign off on acceptance.

## Reproduced public evidence

* Main c20b31108c1f391883ab7baaf2bfb444311dbb68 includes #1 at 4a03e4b.
* Product baseline e8c9250650f4b55cb0d5c071f9b502b22f8ea0a4 is the open #3
  head. Its public 46 cases and prior records remain unchanged.
* Security #2 at abaf8b1d0f5f913f1dea6d879adcf9a2999851df contains the
  workflow assertion repair. Standalone scan and 84 defensive tests passed.
  Applying its diff to #3 in a detached checkout passed the scan, 84 defensive
  tests and 216 combined root tests, plus IPC and loopback checks.
* On #3, Python 3.12.14, `python3 evaluation/reproduce_design.py` passed
  46/46 design cases, 132 root and 63 training tests, v1–3 at 10/10, 17/17,
  22/22, expanded 564/564, blind 565/565 and critical 31/31, and desktop
  checks. These are inherited public baselines.

## New diagnostics frozen before production edits

Run `python3 evaluation/manufacturing_gate.py` on this freeze commit.
Exit 1 and the [ledger](../evaluation/manufacturing_before.json) are expected.
One of 16 controls passed. Six require a valid numerical result. One of six
was correct, three were refused, and two gave incorrect values. The single
explicit false feasible count excludes misleading scalar output and Forge
permission failures. This is a targeted defect and feature sample, unsuitable
as a general accuracy estimate. All cases are public development checks.

| Controls | Classification and independent criterion |
|---|---|
| A–D and C endpoints | A works. Missing stock and worst-case constraints on #3. Bisection of remaining volume gives A. Forward checks at the smallest and largest actual holes decide C and D. |
| fixed-condition, exact-instruction | Spurious conflict for a fixed dimension satisfying a bound. An exact destination was weakened to a maximum. |
| excess-precision | Precision loss, incorrect mathematical equality, false feasible, unsafe confidence. A strictly larger pin cannot fit a smaller bore. |
| clearance-roles | Incorrect physical result. A tolerance was consumed as the pin diameter, reversing the sign of the gap. |
| prefix-case | Unit conversion and physical result. A megavolt times one ampere is a megawatt. |
| F | Unsupported analysis correctly withheld, missing physical inputs omitted. |
| future-date, bool-revision, empty-id, missing-base | Evidence freshness, identity and revision checks accepted invalid proposals. |

No separate false mathematical infeasibility proof was established here.
The false conflict and unsupported features are recorded separately.
Use `python3 evaluation/combined_security.py` to test committed HEAD with
the pinned security diff. It needs both commits locally and a cleanly
applicable diff. No network or changes to either upstream branch are required.
