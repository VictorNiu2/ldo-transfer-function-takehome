**One consequential contradiction remains. Otherwise the architecture is coherent for implementation, with the stated untested limits.**

**The problem:** the whole-file identity conflicts with the build order and the frozen-result rule. It shows up in two ways:

1. **Validation written after the freeze.** ARCHITECTURE section 8 freezes at step 5 and builds `validate` at step 7. Section 5 includes prediction orchestration in the identity, and section 2 places `analyze`, `predict`, `validate` and `all` all in `workflows.py`. Writing `validate` after the freeze would change a hashed file, so `validate` would reject the frozen predictions on its first run.
2. **Comparison fixes after the reference exists.** Comparison shares `analysis.py`, so fixing a metric bug would change the construction identity. `validate` would then demand a new prediction, even though the frozen H is unchanged and the blind result is already spent. That conflicts with section 5's "later diagnostic corrections" and with preserving the original result.

**Smallest fix:**
- Move `compare` and `reference_pole_check` into `compare.py`.
- Move validation and `all` orchestration into `validation.py`.
- Exclude both files from the identity and record their revision separately.
- Keep `analysis.py` limited to solve and reduce, and keep `workflows.py` limited to the construction and prediction paths, so both stay hashed.
- Update the section 2 tables and the section 5 wording, and delete the "if comparison shares `analysis.py`" sentence. The "conservative invalidation" case no longer applies.
- Keep prediction-time reduction checks in `analysis.py`, because they feed the frozen manifest.

If you keep the current files instead, `validate`, `all` and comparison must be finished and tested on nominal before step 5, and any later fix to them would force a non-blind re-prediction. I don't recommend that.

**Minor:** `all` needs a defined LLM archive location or flag, because the CLI examples show neither.

**Checked and consistent:** the b/c sign, the Zint and Ddc formulas, the OP reuse allowlist, the blind ordering, optional Git, AAA scope, symbolic status and the environment pinning.
