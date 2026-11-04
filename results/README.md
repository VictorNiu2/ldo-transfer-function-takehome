# Saved development results

`nominal-development/` contains a nominal-only run of the implemented tool on
2026-11-04, after the implementation review fixes. It includes the descriptor
matrices, pole/residue approximation, operating point, generated decks, raw
ngspice data, comparison metrics, plot, environment, and run ledger.

This is development validation. No A/B/C prediction or reference was produced.
The synthetic cases used by tests all use nominal parameter values and live in
pytest's temporary directories.

To reproduce nominal results, choose a new output directory:

```bash
.venv/bin/ldotf analyze --conditions materials/ldo/conditions.json --out results/nominal-rerun
```

The saved decks/logs record this machine's paths. Rerunning the command generates
decks for the new checkout; the saved decks are provenance, not portable entry
points. Construction-code hashes deliberately prevent reusing these operating
points after code changes.
