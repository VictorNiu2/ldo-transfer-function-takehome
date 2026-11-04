# LDO transfer-function tool: architecture

This is the code structure for [DESIGN.md](DESIGN.md), which remains the source
for method, evidence, limits and tool choices. Nothing here is implemented yet.

## 1. Shape of the system

The tool is a one-way pipeline with one central object, the `DescriptorModel`
(G, C, node order and output vector). Everything before it creates that object.
Everything after it reads that object.

```text
conditions.json + circuit.spi + nominal.cir
        |
     config        resolve one condition, hash inputs
        |
     simulate      generate decks, run ngspice, gate by role, log the run
        |
     model         parse devices, read .op values, stamp G and C
        |
  DescriptorModel  the archived, authoritative H(s)
        |
     analysis      sweep, modes, reduction, external branch, comparison
        |
     plots + artifacts
```

Three rules keep it honest:

1. **One-way data flow.** Reference AC only reaches `analysis.compare`. It never
   flows back into `model`, so a prediction cannot be fitted to its answer.
2. **One door to ngspice.** Only `simulate` starts ngspice, and it checks each
   deck against the role of that run.
3. **Pure core.** `model` and `analysis` never run a simulator or touch the disk.
   They take data and return data, which makes them testable with hand-solved
   circuits.

## 2. Modules

```text
src/ldotf/
  config.py     conditions, overrides, path and hash handling
  simulate.py   deck generation, role gate, ngspice runs, .op parsing, ledger
  model.py      netlist adapter, device checks, stamps, DescriptorModel
  analysis.py   solve, modes, reduction, Zint, comparison metrics
  workflows.py  analyze, predict, validate, all
  plots.py      response, error and pole plots
  cli.py        argument parsing only
  compact.py    optional symbolic form
  experiment.py load-step experiment
scripts/
  llm_predict.py  blind case C call, run once and archived
```

| Module | Owns | Depends on | Must not |
|---|---|---|---|
| `config` | `ResolvedCondition`, input hashes | Standard library | Know about simulation |
| `simulate` | `RunRecord`, `OperatingPoint`, ledger | `config` | Build matrices or read predictions |
| `model` | `DescriptorModel`, parameter-source table | `config`, `OperatingPoint` data | Run ngspice or read AC data |
| `analysis` | `PoleResidue`, `Comparison` | `DescriptorModel` | Run ngspice |
| `workflows` | Run order, prediction freeze | All of the above | Contain device or solver logic |
| `plots` | Figures | Saved arrays | Compute metrics |
| `cli` | Commands and exit codes | `workflows` | Contain logic |

`workflows.py` adds one module to the list in DESIGN section 9. It keeps run
order in one place and leaves `cli.py` thin.

## 3. Core data objects

| Object | Contents | Created by |
|---|---|---|
| `ResolvedCondition` | Variant ID, parameters, corner, temperature, paths, input identity | `config.resolve` |
| `RunRecord` | Role, deck, command, ngspice version, output hashes, status | `simulate.run` |
| `OperatingPoint` | Node voltages and per-device gm, gds, gmbs, C matrix, overlap, junction values, options | `simulate.read_op` |
| `DeviceInstance` | Terminals, l, w, nf, m, polarity, wrapper source | `model.parse_circuit` |
| `DescriptorModel` | G, C, node names, output vector, source table, approximations | `model.build` |
| `Response` | Frequency grid and complex H | `analysis.evaluate` |
| `PoleResidue` | Poles, residues, `Ddc`, reduction error, or a failure reason | `analysis.reduce` |
| `Comparison` | dB, degree and complex errors, worst frequencies, peak and end values | `analysis.compare` |
| `PredictionManifest` | Grid, H, model, reduction, approximations, limits, hash | `workflows.freeze` |

Main function signatures:

```python
resolve(config_path, variant=None, circuit=None) -> ResolvedCondition
run(deck, role, out_dir) -> RunRecord
read_op(record) -> OperatingPoint
build(condition, devices, op) -> DescriptorModel
evaluate(model, freqs) -> Response
internal_impedance(model, freqs) -> Response
replace_output_branch(zint, esr, cout) -> Response
reduce(model, freqs, limits) -> PoleResidue
compare(prediction, reference, limits) -> Comparison
```

## 4. Command flows

### `analyze`

```text
resolve nominal -> run .op [model_construction] -> build model -> evaluate
  -> reduce -> run .ac [nominal_validation] -> compare -> save and plot
```

### `predict`

```text
A, B: load nominal model -> swap output branch -> evaluate -> freeze
C:    run .op at 30 mA [prediction] -> rebuild all device values -> evaluate -> freeze
```

Cases A and B need no simulation. Case C uses one `.op`, and nothing from the
nominal bias carries over except the circuit topology.

### `validate`

```text
find frozen manifest -> verify its hash -> run .ac [validation]
  -> check its bias matches the model bias -> compare -> save and plot
```

`validate` stops with an error if the manifest is missing or changed.

### `all`

This command uses a fresh output folder, runs the steps above in order, and
reuses the archived LLM response. It never makes a new LLM call or replaces
the original blind artifacts.

## 5. Blind-protocol enforcement

| Layer | Mechanism | What it stops |
|---|---|---|
| Deck generation | Commands come from a role allowlist | AC in a prediction deck |
| Deck audit | Checks control blocks, includes and `*#` lines | Hidden commands |
| Run audit | Checks written plot types, fresh files and failure text | Silent ngspice failures |
| Ledger | Hash-linked, append-only `ledger.jsonl` | Unrecorded or reordered runs |
| Freeze | Hash saved before reference exists; `validate` checks it | Post-hoc prediction changes |
| Git | Predictions committed before validation | Weak order evidence, for reviewers |

This is a self-attested record, not tamper-proof evidence, and the report should
say so.

## 6. Output layout

```text
results/run1/
  ledger.jsonl
  environment.json
  nominal/
    inputs.json
    op/           deck, log, parsed values
    model/        G, C, nodes, source table
    transfer/     H(s) evaluator data, poles, residues
    reference/    AC deck, log, data
    comparison/   metrics and plots
  A/ B/ C/
    prediction/   frozen manifest first
    reference/    created only by validate
    comparison/
  llm/            prompt, raw response, metadata, comparison
  experiment/
```

Matrices and arrays use `.npz`. Metadata, metrics and manifests use JSON. Each
artifact records the code and input identity that produced it.

## 7. Tests by layer

| Layer | Tests |
|---|---|
| `config` | Variant overrides stay independent, and bad configs are rejected |
| `simulate` | AC is refused in prediction; failed runs are detected |
| `model` | RC and common-source answers, capacitor row and column sums, wrapper resistance, device-option rejection |
| `analysis` | Solver residuals, direct versus pole-residue form, external-branch identity, phase wrap |
| `workflows` | `validate` refuses a missing or altered manifest |
| End to end | Nominal results stay within declared limits |

## 8. Build order

1. `config`, then `simulate` with `.op` and the role gate.
2. `model`, tested on hand-solved circuits, then on the nominal `.op`.
3. `analysis`, reproducing the spike's nominal result.
4. `workflows.analyze`, plots and the CLI.
5. Freeze, `predict`, and the commit of all predictions and limits.
6. The blind LLM call.
7. `validate`, discrepancies, then the extra experiment and report.

Steps 5 to 7 must stay in this order.

## 9. Extension points

| Change | Where it goes |
|---|---|
| New MOS model or wrapper | `model` device tables and checks |
| New device type | New stamp function in `model` |
| New fixture or topology | Netlist adapter in `model` |
| New variant | `conditions.json` only |
| New metric | `analysis.compare` |

Bias-changing parameters are detected in `workflows`, so a new variant is routed
to a fresh `.op` unless it only touches the output branch.
