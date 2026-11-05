# LDO transfer-function tool

`ldotf` analyzes the small-signal load response of the supplied Sky130 LDO. It
builds H_I(s) = ΔVout(s) / ΔIload(s) from one ngspice DC operating point, with no
fitting to AC data, predicts specified changes, and validates them against ngspice
AC under a blind protocol.

The assignment is in [TASK.md](TASK.md).

**To review this quickly:** read this page, then [docs/REPORT.md](docs/REPORT.md),
especially its physical reading in section 3. [docs/COMPLETION.md](docs/COMPLETION.md)
checks each assignment requirement. Everything in [docs/reviews](docs/reviews/README.md)
is an appendix of process history, and you don't need it to follow the results.

Repository: [VictorNiu2/ldo-transfer-function-takehome](https://github.com/VictorNiu2/ldo-transfer-function-takehome) (private).

## Results at a glance

Each prediction was frozen before its AC reference existed. Nominal is development
validation, not a blind test, because a bug was found and fixed against it.

| Case | Change | Max magnitude error | Max phase error | \|H\| at 10 Hz | Peak (sampled) |
|---|---|---:|---:|---:|---|
| Nominal | None | 0.00008 dB | 0.00064° | 0.2009 Ω | 0.3214 Ω at 676 kHz |
| A | 1.2 µF output capacitor | 0.00007 dB | 0.00052° | 0.2009 Ω | 0.2745 Ω at 575 kHz |
| B | 100 mΩ ESR | 0.00007 dB | 0.00054° | 0.2009 Ω | 0.2761 Ω at 676 kHz |
| C | 30 mA load | 0.00012 dB | 0.00117° | 0.1033 Ω | 0.2938 Ω at 1000 kHz |

- **LLM comparison (case C):** a blind `claude-opus-5-5` call was off by up to 1.02 dB
  and 9.88°, while the tool was off by at most 0.00004 dB and 0.00117° at the same
  13 frequencies. Given the tool's 30 mA operating point in a later, labeled call, the
  LLM improved to 0.14 dB and 0.88°.
- **Load-step experiment:** the linear model stays within 5% of nonlinear ngspice
  transient for steps up to +1 mA (4.0%). It fails at +5 mA (18.1%) and +20 mA (55.9%).

- **What-if sweep:** 1681 Cout and ESR combinations took 1.1 s, about one ngspice AC
  run. Damping collapses to ζ = 0.018 at 0.22 µF and 5 mΩ, and four spot checks
  agree with ngspice within 0.0031 dB and 0.022°.

The AC agreement shows the tool faithfully reproduces ngspice's own linearization.
It does not show large-signal accuracy or agreement with silicon.

**Physically,** the regulator behaves like 0.2 Ω in series with 54 nH at 10 mA. The
peak is that inductance resonating with the output capacitor, near ζ = 0.48. Both
elements scale with pass-device gm, so at 30 mA they nearly halve and the peak
sharpens. The report derives this.

## Where to find each deliverable

| Assignment item | Location |
|---|---|
| Source code | [src/ldotf](src/ldotf) |
| Dependencies | [pyproject.toml](pyproject.toml), [requirements.lock](requirements.lock) |
| Reproduction instructions | [Setup](#setup) and [Commands](#commands) below |
| Transfer functions | `results/run1/nominal/transfer/`, `results/run1/{A,B,C}/prediction/transfer/` |
| Parameters and full matrices | `model/model.npz`, `model/model.json` in each case |
| Condition configurations | [materials/ldo/conditions.json](materials/ldo/conditions.json), and `inputs.json` or `manifest.json` per case |
| Predictions | `results/run1/{A,B,C}/prediction/` |
| Reference simulation artifacts | `results/run1/{nominal,A,B,C}/reference/` |
| Comparison plots and metrics | `results/run1/{nominal,A,B,C}/comparison/` |
| LLM prediction and comparison | [results/run1/llm](results/run1/llm), and the labeled same-inputs call in [results/llm_with_op](results/llm_with_op) |
| Additional experiment | [results/run1/experiment](results/run1/experiment) |
| What-if map and physical reading | [results/whatif](results/whatif), [results/interpretation.json](results/interpretation.json) |
| Report | [docs/REPORT.md](docs/REPORT.md) |

## How it works

```text
conditions.json + circuit.spi + nominal.cir
        |
     config        resolve one condition and hash its inputs
        |
     simulate      generate decks, gate them by role, run ngspice, log the run
        |
     model         parse devices, check them, stamp G and C from .op values
        |
  DescriptorModel  (G + sC)x = b*u, y = c^T*x      <- the official H(s)
        |
     analysis      frequency sweep, poles and residues, reduction
        |
  frozen prediction ---> compare <--- ngspice AC reference
                            |
                      metrics and plots
```

1. ngspice runs a DC operating point, and the tool reads every device's gm, gds,
   gmbs, full charge-derivative matrix, overlap and junction terms.
2. Those values and the external R and C elements are stamped into a 21-node
   descriptor system. H(s) = c^T (G + sC)^(-1) b, with b = -e_vout and c = e_vout, so
   H is negative at low frequency.
3. Poles and residues give a compact real form,
   H(s) = Ddc + Σ r_k / (s − p_k). Its order is chosen per case and must stay within
   0.01 dB and 0.1° of the full model, which remains the official prediction.
4. Case A and B only change the output branch, so they reuse the nominal operating
   point and need no simulation. Case C changes the bias, so it needs one new `.op`.

The method and its evidence are in [docs/DESIGN.md](docs/DESIGN.md). The code
structure is in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

### Blind protocol

- **One door to ngspice.** Only `simulate` runs it, and each run has a role.
  `prediction` decks may contain `.op` only, and the audit rejects anything else.
- **Freeze.** `predict` writes a manifest hashing the condition, code, operating
  point, model and response.
- **Verify before reference.** `validate` refuses to run if any of those changed.
- **Ledger.** Each run and freeze is appended to a hash-linked `ledger.jsonl`.

This is a self-attested record, not tamper-proof proof of timing. Git history adds
a second checkpoint.

The frozen hash covers `__init__.py`, `config.py`, `simulate.py`, `model.py`,
`analysis.py` and `workflows.py`. **Editing any of these makes `results/run1` fail
verification**, so treat them as locked. Changes need a new run directory and a
new, labeled prediction.

## Setup

You need [ngspice](https://ngspice.sourceforge.io/) 47 and Python 3.12 or later, below
3.15. On macOS with Homebrew:

```bash
brew install ngspice python@3.14
```

| Environment | Status |
|---|---|
| Python 3.14 | Used for the archived results |
| Python 3.12 | All tests pass, and a full `all` run gave the same results |
| Python 3.13 | Untested |
| ngspice 47 | Used for the archived results |
| ngspice 46 or 48 | **Refused** with "unsupported simulator" |

> **Warning: ngspice version.** The supplied materials were checked on ngspice 46, but
> this tool only runs simulations on 47. Without ngspice 47, you can still run `verify`,
> `tools/physical_interpretation.py`, and the 86 tests that don't need ngspice:
>
> ```bash
> .venv/bin/python -m pytest -m "not ngspice"
> ```
>
> To try another version, copy the repository, change `SUPPORTED_NGSPICE_MAJOR` in
> `src/ldotf/simulate.py`, and use a new output folder. `simulate.py` is frozen, so the
> copy can't verify `results/run1`. Results on another version are untested.

From the repository root, create the environment, using whichever supported Python
you have:

```bash
python3.14 -m venv .venv
```

```bash
.venv/bin/pip install -r requirements.lock
```

```bash
.venv/bin/pip install -e . --no-deps
```

## Check the saved results

This reruns no simulation. It rechecks the supplied files, nominal provenance,
every frozen file and code hash, and completed validation of every configured
case. It checks freeze → validation start → AC simulation → validation finish
order, matching manifest identities, reference deck/raw hashes, and agreement
between the saved reference response and raw AC data:

```bash
.venv/bin/ldotf verify --conditions materials/ldo/conditions.json --out results/run1
```

## Commands

Every command needs `--conditions` and `--out`. Output folders are never reused,
so choose a new `--out` for your own run. `results/run1` is the archived blind run.

| Command | What it does | Runs |
|---|---|---|
| `analyze` | Builds the nominal model, prints H(s), compares with nominal AC | `.op`, `.ac` |
| `predict --variant X` | Predicts and freezes one case | Nothing, or one `.op` |
| `validate --variant X` | Runs AC after verifying the freeze, then compares | `.ac` |
| `compare-llm` | Compares `<out>/llm`, or `--llm-archive PATH`, with the tool and SPICE | None |
| `experiment` | Runs load steps, after all cases are validated | Transient |
| `verify` | Rechecks a finished run | None |
| `whatif --run DIR` | Maps peaking across Cout and ESR from a finished run | 4 `.ac` spot checks |
| `all` | Runs everything in a new directory, reusing an archived LLM response | All of the above |

`analyze` also accepts `--circuit PATH` to use a different netlist. The netlist must
stay within the [supported scope](#scope). `predict` will then reject that run, because
it reads the circuit named in the configuration, so point the configuration at the
new circuit if you want predictions too.

To reproduce everything, use `all`:

```bash
.venv/bin/ldotf all --conditions materials/ldo/conditions.json --llm-archive results/run1/llm --out results/rerun
```

Or run the steps yourself, starting with the nominal model:

```bash
.venv/bin/ldotf analyze --conditions materials/ldo/conditions.json --out results/myrun
```

Then predict and validate each case, shown here for C:

```bash
.venv/bin/ldotf predict --conditions materials/ldo/conditions.json --variant C --out results/myrun
```

```bash
.venv/bin/ldotf validate --conditions materials/ldo/conditions.json --variant C --out results/myrun
```

`experiment` needs all three cases validated first. A rerun is not a new blind
experiment, because the answers are already known.

To map the output branch from the archived run, without touching it:

```bash
.venv/bin/ldotf whatif --conditions materials/ldo/conditions.json --run results/run1 --out results/my-whatif
```

To recompute the physical reading from saved matrices, with no simulation:

```bash
.venv/bin/python tools/physical_interpretation.py materials/ldo/conditions.json results/run1 results/my-interpretation.json
```

**Exit codes:** 0 means success, and 2 means a checked error, printed as one line.
A case outside its limits still exits 0, and `within_limits` in its metrics is false.

## Output layout

```text
results/run1/
  ledger.jsonl        hash-linked record of every run and freeze
  environment.json    ngspice, Python, NumPy and platform versions
  nominal/
    inputs.json       resolved condition and code hashes
    op/               .op deck, log, raw output, parsed values
    model/            G, C, b, c, node names, sources, approximations
    transfer/         H(s) data, poles, residues, frequency response
    reference/        AC deck, log, raw output, response
    comparison/       metrics.json and response.png
  A/, B/, C/
    prediction/       manifest.json plus op/, model/ and transfer/
    reference/        created by validate only
    comparison/       metrics.json and response.png
  llm/                prompt, raw response, metadata, comparison and plot
  experiment/         transient decks, summary.json, load_step.png
  diagnostics/        post-reference body-network check
```

More detail is in [results/README.md](results/README.md).

## Repository layout

| Path | Contents |
|---|---|
| `src/ldotf/` | The package |
| `tests/` | Test suite |
| `scripts/llm_predict.py` | The one-time blind LLM call. It refuses to run if a bundle or case C reference exists |
| `tools/mutation_check.py` | Confirms the tests catch injected bugs |
| `tools/body_network_diagnostic.py` | Post-reference `rbodymod=0` check. It refuses to rerun over its output |
| `tools/physical_interpretation.py` | Resistor-and-inductor reading and divider sensitivity, from saved matrices |
| `materials/` | Supplied circuit, fixture, conditions and models, unchanged |
| `results/` | Saved runs |
| `docs/` | [Report](docs/REPORT.md), [design](docs/DESIGN.md), [architecture](docs/ARCHITECTURE.md), [reviews](docs/reviews/README.md) and [spikes](docs/spikes/README.md) |

| Module | Role | Frozen |
|---|---|---|
| `config.py` | Resolves a condition and hashes inputs | Yes |
| `simulate.py` | Decks, role audit, ngspice runs, parsing, ledger | Yes |
| `model.py` | Netlist parsing, device checks, stamps | Yes |
| `analysis.py` | Solve, modes, reduction | Yes |
| `workflows.py` | Construction, prediction, freeze | Yes |
| `compare.py` | Error metrics, bias agreement, LLM anchors | No |
| `validation.py` | Reference runs, reports, `verify`, `all` | No |
| `experiment.py` | Load-step experiment | No |
| `whatif.py` | Output-branch sweep from a finished run | No |
| `plots.py`, `cli.py` | Figures and command line | No |

## Testing

```bash
.venv/bin/python -m pytest
```

Tests include hand-solved circuits, parser and option rejection, wrong-role decks and
altered frozen files. They never simulate cases A, B or C: protocol paths use
synthetic variants whose values equal nominal.

To confirm the tests catch a set of injected bugs:

```bash
.venv/bin/python tools/mutation_check.py scratch/mutants
```

It first requires the unmodified suite to pass, then edits a new temporary copy
inside the specified folder. Existing files in that folder are preserved. It takes
a few minutes.

## Scope

**Supported and tested:** the supplied seven-MOSFET LDO and fixture, ngspice 47,
BSIM4v5 Sky130 1.8 V wrappers, TT at 27 °C, and parameter changes through
`conditions.json`. `whatif` changes Cout and ESR only, at the run's bias.

**Not supported:** other device families, reverse-mode operation, NQS, `rgatemod`, or
floating ideal sources carrying signal. The tool rejects cases it can detect instead
of guessing. Other corners and temperatures are untested.

**Specific to this LDO:** the wrapper parser, resistance expressions, option list and
output-branch detection. The stamping, solver, reduction, comparison and protocol
code do not depend on this topology. See section 7 of the
[report](docs/REPORT.md) for what another circuit would need.

## Limitations

- All agreement is with ngspice models, with no layout parasitics or measurement.
- Only case C is an independent bias point. Nominal isn't blind, and A and B share
  its operating point.
- The body resistor network is omitted. Its effect is tiny at the tested biases.
- The package was checked on ngspice 46 and this work used 47. The difference was
  not tested, and simulations refuse other versions.
- Some netlist assumptions would block other circuits. Each raises an error, and
  section 7 of the report lists them.
- No symbolic expression is delivered. The delivered forms are the matrix model and
  a pole-residue approximation.

The report also lists unfinished work.

## AI use

Claude Code and Codex were used for design, code and review. Their review records are
in [docs/reviews](docs/reviews/README.md). AI assistance was confirmed as allowed. The
blind LLM prediction was a separate, tool-free call with no shared session context.
Reused ideas and code from the author's earlier small-signal project are noted in the
files that use them.
