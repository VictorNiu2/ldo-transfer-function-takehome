# Feasibility spikes

These scripts tested the approach on the nominal case before the tool existed. They
are kept as design evidence and are not part of the tool. Use `ldotf` for results.

| Script | Purpose |
|---|---|
| `spike.py` | Can an operating-point model reproduce nominal AC? |
| `spike2.py` | Two-pole reduction and output-branch identity |
| `numeric_bench.py` | Solver, pole and AAA comparison |
| `symbolic_bench.py` | Symbolic derivation and capacitance ablation |

Run them with an output folder and the materials folder. For example, from the
repository root:

```bash
.venv/bin/python docs/spikes/spike.py results/spike-scratch materials
```

Their error figures predate the production stamps, so use the
[report](../REPORT.md) for final numbers.
