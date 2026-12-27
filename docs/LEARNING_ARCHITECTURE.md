# SZM AI learning architecture (corrected)

Conversation history is not learning. This document fixes the semantics
that earlier interface code blurred (`learningEngine.ts` stored snippets
with hard-coded `confidence: 0.8, processed: true`; `memorySystem.ts`
recorded interactions with hard-coded `confidence: 0.85`; Ollama
"training" stored a prompt string in localStorage).

## The six distinct things

| Layer | Where it lives | What it proves | May it answer engineering questions? |
|---|---|---|---|
| Conversation history | `memorySystem.ts`, Console messages | That a conversation happened | No |
| Temporary/candidate memory | `learningEngine.ts` (`unverified-candidate`), pipeline candidates | That text was stored | No |
| Retrieved information | `KnowledgePart`, local statistical model | That a source says something | As evidence only, labelled by source |
| Verified engineering knowledge | `szm_ai` deterministic parts + promoted corpus (`learning_pipeline.py`) | That a rule/calculation was checked | Yes, via deterministic parts |
| Approved training examples | `learning_pipeline.py export` (promoted only) | Dataset-prep records | n/a (feeds training runs) |
| Trained model versions | `training/registry.py` adapters (Colab runs) | That weights were trained and gated | Only as last-resort reasoning, never overriding deterministic parts |

Actual weight training exists only in the Colab pipeline
(`training/continual_train.py`, QLoRA). Nothing in the desktop app trains
weights; `ollamaIntegration.trainWithData` stores context text and is
labelled simulated training in code comments/audit docs.

## Controlled pipeline (`training/learning_pipeline.py`)

```
thread/web/model text ──submit──▶ candidate ──validate──▶ validated ──approve──▶ approved ──promote──▶ revision N (verified corpus)
                                     │ blocked/rejected        │
                                     └─ license/provenance ────┘
held-out/blind prompt hashes ──▶ hard reject at submit (contamination guard)
rollback(revision) ──▶ current pointer moved back; artifacts never deleted
```

Gates at submit: recognised license + source provenance required;
exact/near duplicates rejected (existing record never overwritten);
held-out benchmark and blind-set prompts rejected by SHA-256 of the
normalized prompt; contradictions against the promoted corpus blocked.

Validation: calculable claims are recomputed by the deterministic core —
match → `validated`, mismatch → `rejected`. Non-calculable material stays
`candidate` (`unverifiable-by-deterministic-core`) and can only be
approved by a named human override. Web/model output gets no free pass:
origin is recorded and the same validation applies.

Promotion is revisioned and reversible; `export` emits training examples
from the current promoted revision only. Continual-training checkpoints
(Colab continuation, adapter registry, rollback of weights) remain in
`training/` (`registry.py`, `promote_adapter.py`) and are gated by
`docs/MODEL_ORCHESTRATION_POLICY.md`.

## Transparent status

- TS candidates: `verificationStatus: 'unverified-candidate'`,
  `confidence: 0`, `processed: false` (legacy localStorage entries are
  demoted to candidate on load).
- Memory entries: `confidence: 0` = "not assessed", displayed as
  "Avg Confidence (not verification)".
- Python results: `verification_status` distinguishes
  `deterministic-verified`, `deterministic-insufficient-evidence`,
  `evidence-only`, `model-unverified`, `unanswered`.

Retrieved or stored text must never be presented as verified engineering
truth, and unverified AI-generated answers must not be recycled as
training truth without the validation path above.
