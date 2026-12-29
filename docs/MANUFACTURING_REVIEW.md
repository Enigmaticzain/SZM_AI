# Review and continuation

This implementation depends on [#3](https://github.com/Enigmaticzain/SZM_AI/pull/3)
at `e8c9250`. It targets `engineering/explainable-design-reasoning` from
`engineering/manufacturing-optimization`. Main was `c20b311` including
[#1](https://github.com/Enigmaticzain/SZM_AI/pull/1). Security
[#2](https://github.com/Enigmaticzain/SZM_AI/pull/2) at `abaf8b1` was
tested separately and in a temporary combined checkout. Its owner retains
that branch. No Forge repository file, desktop permission, release workflow,
security control or training record was edited.

**The prior 313-case evaluation is unavailable.** See the
[search record and defect classifications](MANUFACTURING_BASELINE.md).
All new evidence here is synthetic, public and author-visible. The original
evaluation remains unrun. No independent approval or production release is claimed.

## Reproduce from GitHub

```bash
git clone --branch engineering/manufacturing-optimization https://github.com/Enigmaticzain/SZM_AI.git
cd SZM_AI
git rev-parse HEAD
git cat-file -e 'abaf8b1d0f5f913f1dea6d879adcf9a2999851df^{commit}'
python3 evaluation/replay_manufacturing.py --security
python3 evaluation/profile_manufacturing.py
python3 -m forge_integration.manufacturing_demo --json
```

If the security object is absent, fetch the pinned revision from the
authorized origin before disconnecting. The historical replay needs a full
clone containing `49479b5`. Its script checks that the diagnostic source and
recorded answers match the frozen objects, replays the old package and
compares current ledgers. The security check uses committed HEAD. The other
tests run the working tree. Use a clean checkout for review. The desktop
tests need a local loopback port. No training or internet is needed at runtime.

## Checkpoints and measurements

| Commit | Purpose |
|---|---|
| `49479b5` | Freeze #3 controls and combined security reproduction |
| `3954f2c` | Repair SI interpretation, lossy quantities, fixed constraints and evidence validation |
| `0315be9` | Add finite search, common-hole window, interval propagation and model tests |
| `e63554a` | Integrate versioned proposals, fit, DC and public demonstrations |
| `49010a2` | Fix thermal rounding, report objective trade-offs, add forward verification and CPU profiles |
| `7932df8` | Accept labelled drawing clauses and automate baseline and current replays |

The extra thermal regression was found after the diagnostic freeze.
A 1.0000004 W load at 1 K/W against a 1 K limit was classified within
the limit after premature six-place input formatting. Forge now serializes
the supplied magnitude before invoking the core and compares the decimal
product to the limit. The original diagnostic ledger is unchanged.

| Check | #3 before edits | Implementation |
|---|---:|---:|
| [Frozen diagnostics](../evaluation/manufacturing_before.json) and [current run](../evaluation/manufacturing_after.json) | 1/16 | 16/16 |
| Correct positive controls | 1/6 | 6/6 |
| Explicit false feasible / false refusals in diagnostics | 1 / 3 | 0 / 0 |
| [Forward verification](../evaluation/manufacturing_verification.json) | unavailable | 38/38, 21/21 positives, 0 false feasible, 0 false refusals |
| Design benchmark | 46/46 | 46/46, all 7 required rejections |
| Root and training unit tests | 132 and 63 | 154 and 63 |
| Acceptance v1, v2, v3 | 10, 17, 22 passed | 10, 17, 22 passed |
| Expanded, blind, critical | 564, 565, 31 passed | 564, 565, 31 passed, zero false release |
| Security tests / combined root | 84 / 216 | 84 / 238 |
| Security gate and desktop checks | Pass | 0 errors, 0 warnings, 7 informational entries. IPC and HTTP pass |

The 38 forward decisions count 29 individual stock rows and nine scenario
checks. The oracle evaluates 629 corners, including every independent
hole extreme for C, E and G. These counts overlap the unit tests. Summing
them would overstate coverage. The old positive scalar clearance result and
invalid proposals are distinct from explicit false feasible classifications.
No tests were skipped within the executed gates. No live Forge edit, packaged
Electron test, RL simulation, model training or physical test was performed.

### Performance and numerical reuse

[Measurements](../evaluation/manufacturing_profile.json) on `49010a2`,
CPython 3.12.14, Linux x86-64. One fresh process per workload, one search
per call, structured core output including parsing and alternatives.
First calls include deferred imports. Warm samples are 100 calls per small
study and five per large inventory. RSS is process high-water memory including
Python. This excludes JSON serialization, network transport and UI rendering.

| Workload | Candidates or analytic witnesses | First ms | Warm median ms | Peak MiB |
|---|---:|---:|---:|---:|
| A continuous | 1 | 17.04 | 0.628 | 14.50 |
| B nominal | 5 | 22.77 | 1.070 | 14.62 |
| C bounded | 5 | 17.55 | 1.104 | 14.75 |
| D infeasible | 1 | 15.26 | 0.623 | 14.62 |
| E joint | 15 | 19.43 | 2.531 | 14.88 |
| Fit / DC | 3 each | 12.19 / 14.71 | 0.452 / 0.469 | 14.62 / 14.50 |
| Bounded inventory | 256 | 62.88 | 31.766 | 17.00 |
| Bounded inventory | 4,096 | 754.36 | 528.260 | 53.21 |

The observed B to C median difference was 0.034 ms in this run, subject to
timing noise. The reference solid is computed once per request. Nominal
studies reuse one ranking. A lexicographically sorted frontier avoids a
full pairwise comparison for common single-priority searches. Every
stock size is still re-evaluated. The existing graph retains within-request
dependency invalidation. No cross-project cache or GPU was introduced.

Run `python3 -m cProfile -s tottime evaluation/profile_manufacturing.py stock-256`.
The exploratory profile spread time across constraint evaluation, row creation,
endpoint arithmetic and conversion. No individual native kernel justified a
Rust/PyO3 dependency. If larger workloads become necessary, measure serialization
and compact the repeated per-row evidence first. Preserve decimal comparisons,
full rejection evidence, responsive cancellation and revision isolation.

## Technology register

**Adopted runtime.** Existing [CPython 3.12.14](https://github.com/python/cpython/tree/v3.12.14)
with [PSF terms and bundled notices](https://docs.python.org/3/license.html).
Commercial use is permitted with applicable notices retained. Install Python
3.11+ only. No new package, service, data, native binary or model weight was
added. The implementation uses decimal scaling and substitution,
`itertools.product`, monotone extrema, lexicographic ordering and dominance.
The measured total process cost appears above. Finite precision and exponential
product size bound applicability. An integer-scaled constraint solver would
require a new discretization, precision policy and solver runtime. Existing
[SZM_AI #3](https://github.com/Enigmaticzain/SZM_AI/tree/e8c9250650f4b55cb0d5c071f9b502b22f8ea0a4)
provides the unit table, graph, contracts and reference client under the
project's existing distribution terms. No third-party redistribution rights
are inferred for the project itself.

**Research only.** The following projects were reviewed as alternatives or
method references. None was installed or copied. Recheck code, solver,
binary, dataset and weight licenses separately before any future adoption.

| Candidate | Evaluation and selection boundary |
|---|---|
| [SymPy](https://github.com/sympy/sympy), [SciPy](https://github.com/scipy/scipy) | Symbolic inequalities and bracketed roots are useful oracles. The inverse and forward bisection here are short and reproducible offline. |
| [Z3](https://github.com/Z3Prover/z3), [OR-Tools](https://github.com/google/or-tools), [CVXPY](https://github.com/cvxpy/cvxpy) | Consider logic or CP-SAT for large coupled stock rules. CP-SAT requires integer encoding. Discrete materials and the product of area and thickness are outside a straightforward convex formulation. |
| [OpenMDAO](https://github.com/OpenMDAO/OpenMDAO) | Coupled residuals and derivatives are useful for expensive multidisciplinary studies. The current dependencies have closed extrema. |
| [pymoo](https://github.com/the-dual-space/pymoo/blob/main/pymoo/util/nds/non_dominated_sorting.py) | Inspected nondominated sorting in the upstream repository. Exact finite fronts allow deterministic checking without evolutionary search. |
| [Optuna](https://github.com/optuna/optuna), [BoTorch](https://github.com/meta-pytorch/botorch) | Trial sampling and Bayesian optimization suit costly evaluations. A sampled miss cannot certify impossibility. |
| [OpenTURNS](https://github.com/openturns/openturns), [SALib](https://github.com/SALib/SALib) | Propagation and global sensitivity are future tools for characterized distributions. Only closed bounds were supplied. |
| [Pint](https://github.com/hgrecco/pint), [CoolProp](https://github.com/CoolProp/CoolProp) | Dimension algebra and thermophysical properties have wider domains. Reuse the local table and supplied densities for these models. |
| [Hypothesis](https://github.com/HypothesisWorks/hypothesis) | Generative strategies and shrinking are useful. Seeded generators and exhaustive small cases keep the gate dependency-free. |

[Deb et al., NSGA-II](https://doi.org/10.1109/4235.996017) describes
multiobjective ranking. The implementation uses direct finite dominance,
without population sampling. [Interval analysis](https://doi.org/10.1137/1.9780898717716)
motivates treating dependence explicitly. For instance, the maximum of
`min(pitch, length − pitch)` is at the permitted pitch closest to half length.
Use [Hugging Face CADGenBench](https://github.com/huggingface/cadgenbench)
as a future lead for separating generation from constrained edit tests.
No benchmark submissions, restricted supplier data or weights were used.

Read-only Forge references were [research #158](https://github.com/Enigmaticzain/szm_forge/tree/801bf36b86515243906c2b69841bfa2b20013f2d/docs/engineering/research)
and [integration #234](https://github.com/Enigmaticzain/szm_forge/tree/20c50ff7546f9a5c2827d0c0a9fadb0d7f0a2d98/docs/reports/ops-core-integration-2027).
The EIL-MASS examples motivate independent mass and unit checks. The
research library keeps reviewer identity separate. The integration work
distinguishes preview from commit, derived results from authored state,
and checks invalidation. Here all changes remain advisory, identity-bound
snapshots. No Forge research result is presented as a local replay.

## Next reviewer

1. Start from the PR head, refresh the upstream heads and repeat the commands
   above. Inspect [the engineering workflow](../.agents/skills/szm-engineering-validation/SKILL.md).
2. Independently generate unseen boundary cases, including near-tangency,
   asymmetric tolerances, missing cost, changes in material and inconsistent
   revisions. Preserve a private answer key. Investigate any false feasible
   result before approval.
3. If the historical bundle becomes available, follow the private custody
   procedure in [the baseline record](MANUFACTURING_BASELINE.md). Compare
   aggregates without exposing held-out prompts or answers.
4. After #3 integrates, preserve the dependent commits and rerun against
   the actual merged base and security revision. Have the Forge owner
   validate live permissions, stale evidence and application-side rounding.
   No merge, approval or production qualification has been performed.
