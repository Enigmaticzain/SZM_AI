# SZM Forge integration (contract 1.0)

SZM AI as a separately maintainable engineering-intelligence service for
SZM Forge. **Forge is not modified by this work.** This package is the
SZM_AI-side reference client + contract for the Forge architecture agent
to adopt, adapt or reject.

Context inspected (read-only): SZM Forge PR #157 (core engineering
contracts; architecture manifest v1 with owners ARC-COMPONENT-001,
ARC-PERSISTENCE-001, ARC-RESULTS-001, ARC-SOLVER-001; human approval of
AI proposals; revision checks) and PR #158 (engineering-intelligence
research library). This contract mirrors those patterns: component
identity, revision-bound evidence, result validity, material provenance,
and approval-gated proposals.

## Run the demonstrations

```bash
python3 -m forge_integration.examples
python3 -m unittest tests.test_forge_integration -v
```

| # | Fixture | Expected status |
|---|---|---|
| 1 | fastener preload stress (12 kN, Ø8 mm → 238.73 MPa) | `ok` |
| 2 | gearbox 3:1, 3000 rpm in → 1000 rpm out | `ok` |
| 3 | steel S355 Young's modulus (nominal 200 GPa, verify) | `ok` |
| 4 | thermal: 18 W × 2.5 K/W = 45 K, within 60 K limit, fresh evidence | `ok` |
| 5 | same thermal request with revision-3/expired evidence | `stale-evidence` |
| 6 | design-change proposal (ratio change, base revision 7) | `proposal` (Forge approval required) |
| 7 | fastener question without diameter | `missing-input` |
| 8 | preload given in kg (mass, not force) | `invalid` |

## Contract summary

Machine-readable details: `integration_manifest.json`. Typed dataclasses:
`contract.py` (`ProjectContext`, `ComponentRef`, `QuantityValue`,
`MaterialRef`, `EvidenceRef`, `DesignProposal`, `permission_decision`).

Invariants, enforced in code and tests:

- `may_mutate_project` is **false on every response**; direct mutation
  operations are `denied`. SZM AI proposes; Forge applies changes through
  its own permissioned commands with human approval.
- Stale evidence (older revision, superseded, or expired) yields
  `stale-evidence` and no interpretation.
- Dimension-incompatible or unphysical quantities yield `invalid`;
  absent required quantities yield `missing-input`. Neither is replaced
  by a fabricated number.
- Material properties are nominal textbook values with provenance and a
  verification warning — not design allowables.

## Revision-bound analysis

`python3 -m forge_integration.design_demo --json` exercises the additive
`analyze_design` method. For a feasible change the client reuses the existing
`design_change_proposal` envelope. For a calculation with no proposed edit, read
`detail.core.analysis.status` even when the envelope says `ok`. A completed
infeasibility proof is a successful analysis. See the
[worked example](../docs/DESIGN_REASONING.md) before displaying or reviewing a result.
