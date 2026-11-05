# Saved results

| Path | Contents |
|---|---|
| `run1/` | The archived blind run. This is the result of record. |
| `llm_with_op/` | Later LLM call with the 30 mA operating point. Not blind in order |
| `whatif/` | Cout and ESR map, with its own ledger and spot checks |
| `interpretation.json` | Resistor-and-inductor reading and divider sensitivity |
| `reproduction_summary.json` | Metrics from a later clean-clone rerun, labeled as a reproduction |
| `final_review_verification.json` | Checks from Codex's final review and full rerun after the verification fixes |
| `nominal-development/` | An earlier nominal-only development run, from before the blind run |

## How to read `run1`

Start with `comparison/response.png` and `comparison/metrics.json` in each case.

| File | Meaning |
|---|---|
| `ledger.jsonl` | Every simulation, freeze and validation, in order and hash-linked |
| `environment.json` | Simulator and library versions |
| `*/prediction/manifest.json` | Hashes that bind one frozen prediction |
| `*/transfer/transfer_function.json` | H(0), reduced form, finite poles and checks |
| `*/transfer/response.csv` | Frequency, real, imaginary, magnitude and phase |
| `*/model/model.npz` | G, C, b and c matrices |
| `*/model/model.json` | Node names, parameter sources, approximations, device diagnostics |
| `*/op/` | `.op` deck, log, raw file and parsed device values |
| `*/reference/` | AC deck, log, raw file and response |
| `llm/` | Prompt, raw response, parsed values, metadata, comparison and plot |
| `experiment/` | Transient runs, `summary.json` and `load_step.png` |
| `diagnostics/body_network/` | Post-reference `rbodymod=0` check |

Cases A and B have no `op.cir` of their own, because they reuse the nominal operating
point. Their `op/operating_point.json` is that copied data.

Check the record without simulating:

```bash
.venv/bin/ldotf verify --conditions materials/ldo/conditions.json --out results/run1
```

Saved decks and logs include this machine's paths. They are provenance, not portable
entry points. To rerun, generate new output in a new folder, as the main
[README](../README.md) describes.
