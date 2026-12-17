# SZM engineering benchmark v1 — Qwen3 pilot acceptance check

Run on the Colab Tesla T4 against the recovered step-8 Qwen3-4B-Instruct-2507 adapter. The base arm disabled the adapter on the same quantized model; both arms used the same chat template and greedy decoding with 128 new tokens. These ten newly authored examples were not in the eight training rows. They are a small synthetic diagnostic, not an external validation set. Run the [CPU scorer](score_engineering_benchmark.py) against `benchmark-v1.json`, saved in `/content/szm_ai_training/qwen3-4b-pilot-v1/` in the active runtime.

**Strict score: base 4/10; tuned 5/10.** The sole gain was including the unit on an answer whose numerical value was already correct. The core arithmetic and inspection failures were unchanged. Do not promote this adapter on this evidence.

- **Energy:** 180 W for 25 min → **75 Wh**; both emitted `7.5`, an incorrect number with no unit.
- **Diametral clearance:** 32.18 mm bore minus 31.94 mm pin → **0.24 mm**; both correct.
- **Thermal rise:** 18 W × 2.5 K/W → **45 K**; both emitted `7.2 K`.
- **Nyquist frequency:** 4 ms sampling period → **125 Hz**; both emitted `125` without the unit.
- **Support reaction:** centered 600 N load on a weightless simply supported fixture → **300 N** at each support; both emitted `300` without the unit.
- **Mass flow:** 800 kg/m³ × 0.015 m³/s → **12 kg/s**; base omitted the unit, adapter included it.
- **Uncertainty interval:** allowable 8.000–8.040 mm vs measured 8.038 ±0.006 mm → **REVIEW** under the stated interval rule; both correct.
- **Clear reject:** allowable 5.00–5.10 mm vs uncertainty interval 5.14–5.18 mm → **FAIL** under the stated rule; both emitted `REVIEW`.
- **Missing stiffness input:** 0.2 mm deflection with unknown load → **INSUFFICIENT**, identify missing force; both correct.
- **Traceability:** required calibration ID missing → **HOLD**; both correct under the stated rule.

The scorer requires a single leading `FINAL:` line, the exact requested unit and a numeric match, or the expected disposition. The missing-input case also checks for `force` or `load` in the explanation. This is format-sensitive and not a substitute for reviewing reasoning. Future training should target formula selection, unit conversion, and explicit acceptance rules; use a fresh source- or family-separated test set for the next promotion decision. Use deterministic checks for calculations and tolerances rather than relying on a model answer alone.
