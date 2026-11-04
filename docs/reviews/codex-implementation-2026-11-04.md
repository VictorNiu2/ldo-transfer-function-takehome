# Review of Claude's first implementation

Reviewed the production modules, tests, and reproduction contract against
`TASK.md`, `DESIGN.md`, and `ARCHITECTURE.md`. The original implementation is
preserved in commit `a48b457`. That baseline passed all 124 existing tests.

## Findings resolved

1. **[P1] Reused nominal bias was not bound to the resolved nominal inputs.**
   `_nominal_origin` checked materials and code, but never compared the saved
   condition identity. Changing `REFERENCE_V` from 0.8 to 0.81 in a separate
   configuration could therefore freeze a branch-only prediction using the old
   bias. The regression reproduced this without running changed-bias SPICE.
   Prediction now rejects a changed nominal identity before creating case data.

2. **[P1] Saved nominal device parameters could change without invalidating reuse.**
   The OP identity was its source-log hash; the parsed JSON itself was unbound.
   Editing the saved pass-device `gm` by 10% still produced a frozen prediction.
   Construction now records hashes of inputs and parsed OP in the ledger, and
   reuse verifies both, the construction record, and the original simulator log.
   Existing runs without these hashes must be reconstructed in a fresh directory.

3. **[P1] Invalid LLM archives failed after reference simulations.**
   `all` originally checked only file presence and JSON syntax. An unknown case,
   missing/empty anchors, invalid frequencies or nonfinite responses could let
   all references run before comparison failed. Archive validation now checks
   the selected case, numerical values, reference-grid anchors, metadata, and
   nonempty prompt/response before the first simulation. A simulator sentinel
   confirmed the baseline started work on all eight malformed parsed bundles.

These changes preserve the mathematical model and the nominal numerical result.
They do not make the local hash ledger externally tamper-proof; the Git history
provides a separate checkpoint.

## Verification

- All 10 initial regression cases failed on the baseline for the expected reason.
- The final suite passes **136 tests**, including missing/changed OP source logs.
- Only nominal and synthetic nominal-valued cases were simulated. No held-out
  A/B/C operating point, prediction, or reference AC was generated in this review.
- All supplied files still match `MANIFEST.sha256.json`.
- A fresh production nominal run is saved in `results/nominal-development/`.
  Maximum error versus ngspice is **0.00008019 dB** and **0.00063949 degrees**;
  model/reference OP voltages and drain currents match exactly.
- The delivered two-pole approximation differs from the full descriptor by
  0.00009884 dB and 0.00062431 degrees on the evaluation grid.

## Remaining work

The implementation is ready for the next experimental stage, not a finished
submission. Frozen A/B/C predictions, the blind LLM call/archive, the additional
applicability experiment, and the final report remain outstanding. `ldotf all`
still reports the pending experiment and exits 3. Nominal agreement alone does
not establish accuracy at the 30 mA bias.
