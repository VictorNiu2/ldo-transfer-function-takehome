# LDO transfer-function tool: architecture

This is the code structure for [DESIGN.md](DESIGN.md), which remains the source
for method, evidence, limits and tool choices. Implementation status is in section 10.
Reviewed with the original Claude author session; decisions and the exchange
are preserved in [the architecture review](reviews/architecture-2026-11-04/README.md).

## 1. Shape of the system

The tool is a one-way pipeline with one central object, the `DescriptorModel`
(G, C, signed input vector b, output vector c, units and node order).
Everything before it creates that object.
Everything after it reads that object.

```text
conditions.json + circuit.spi + nominal.cir
        |
     config        resolve one condition, hash inputs
        |
     simulate      generate decks, run ngspice, gate by role, log the run
        |
     model         parse supplied text, consume parsed OP, stamp G and C
        |
  DescriptorModel  the archived, authoritative H(s)
        |
     analysis      sweep, modes, reduction, external branch
        |
  frozen prediction ---> compare <--- reference AC
                            |
                      plots + artifacts
```

Three rules keep it honest:

1. **One-way data flow.** Reference AC reaches `compare.compare` and the optional
   validation-only `reference_pole_check`. Neither may mutate a frozen model or
   choose its stamps, reduction order or parameters. Nominal reference AC has
   informed development; held-out predictions must be frozen before reference.
2. **One door to ngspice.** Only `simulate` starts ngspice, and it checks each
   deck against the role of that run.
3. **Pure core.** `model`, `analysis` and `compare` never run a simulator or touch the disk.
   They take data and return data, which makes them testable with hand-solved
   circuits.

## 2. Modules

```text
src/ldotf/
  config.py     conditions, overrides, path and hash handling
  simulate.py   deck generation, role gate, ngspice runs, .op parsing, ledger
  model.py      netlist adapter, device checks, stamps, DescriptorModel
  analysis.py   solve, modes, reduction, Zint, prediction-time reduction checks
  workflows.py  nominal construction, predict, freeze, construction artifact IO
  compare.py    reference metrics, OP agreement, optional reference pole checks
  validation.py analyze/validate/all sequencing, reference and reporting artifact IO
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
| `analysis` | Responses, reductions and prediction-time reduction errors | `DescriptorModel` and input arrays | Run ngspice, read reference AC or mutate the supplied model |
| `workflows` | Construction/prediction order, input/model artifact IO, freeze | `config`, `simulate`, `model`, `analysis` | Contain device/solver logic or read reference AC |
| `compare` | Reference comparisons, OP agreement, optional reference diagnostics | Frozen data and reference arrays | Run ngspice, read files, alter model parameters or select prediction order |
| `validation` | `analyze`/`validate`/`all` sequencing, reference/report IO | `workflows`, `simulate`, `compare`, `plots` | Implement its own construction path or replace frozen predictions |
| `plots` | Figure files | Arrays supplied by `workflows` or `validation` | Compute metrics |
| `cli` | Commands and exit codes | `workflows`, `validation` | Contain logic |

`workflows.py` owns construction/prediction; `validation.py` calls those same
entry points when coordinating nominal analysis and a full reproduction.
This file boundary lets comparison/reporting fixes retain their own revision
without changing the prediction-producing code identity. It does not permit
validation to alter frozen responses or recalibrate a model from reference AC.

`config`/`workflows` load circuit and fixture text; `model.parse_circuit(text)`
parses the supported syntax without disk IO. `simulate` owns simulator files
and OP parsing. `workflows` serializes construction/prediction objects to
JSON/NPZ and reads them back; `validation` owns reference and reporting IO.
`plots` writes figures. The optional symbolic module is a reporting aid;
the additional experiment is a required Task 3 deliverable.

## 3. Core data objects

| Object | Contents | Created by |
|---|---|---|
| `ResolvedCondition` | Variant ID, parameters, corner, temperature, paths, input identity | `config.resolve` |
| `RunRecord` | Role, deck, command, ngspice version, output hashes, status | `simulate.run` |
| `OperatingPoint` | Node voltages and per-device gm, gds, gmbs, C matrix, overlap, junction values, options | `simulate.read_op` |
| `DeviceInstance` | Terminals, l, w, nf, m, polarity, wrapper source | `model.parse_circuit(text)` |
| `DescriptorModel` | G, C, b, c, node names, input/output units and normalization, source table, approximations, OP/input identity, external-branch metadata | `model.build` |
| `Response` | Frequency grid, complex values, units, quantity/sign convention and model identity | `analysis.evaluate` |
| `PoleResidue` | Poles, residues, `Ddc`, reduction error, or a failure reason | `analysis.reduce` |
| `Comparison` | dB, degree and complex errors, worst frequencies, peak and end values | `compare.compare` |
| `PredictionManifest` | Canonical resolved inputs, code/material/OP identities, model/response/reduction file hashes, approximations, limits, manifest hash | `workflows.freeze` |

The normalized equations are `(G+sC)x=b*u`, `y=c^T*x`, so
`H(s)=c^T solve(G+sC,b)`. In this fixture, after grounding vss,
`b=-e_vout`, `c=e_vout`, u is load current in amperes leaving vout, y is output
voltage in volts, and H is in ohms. Serialize both vectors; the sign must not
be inferred from a file name or plotting convention.

Main function signatures:

```python
resolve(config_path, variant=None, circuit=None) -> ResolvedCondition
parse_circuit(circuit_text, fixture_text) -> list[DeviceInstance]
run(deck, role, out_dir, provenance) -> RunRecord
read_op(record) -> OperatingPoint
build(condition, devices, op) -> DescriptorModel
evaluate(model, freqs) -> Response
internal_impedance(model, freqs) -> Response
combine_output_branch(zint, esr, cout) -> Response  # alternate sampled evaluator
reduce(model, freqs, limits) -> PoleResidue
compare(prediction, reference, limits) -> Comparison
reference_pole_check(reference, frozen_model) -> Diagnostic  # optional
```

## 4. Command flows

### `analyze`

```text
resolve nominal -> run .op [model_construction] -> build model -> evaluate
  -> reduce -> run .ac [nominal_validation] -> compare -> save and plot
```

### `predict`

```text
A, B: verify nominal OP/input identity -> build(variant, devices, nominal_op)
        -> evaluate -> attempt reduction -> freeze case-specific model and response
C:    run .op at 30 mA [prediction] -> build(C, devices, new_op)
        -> evaluate -> attempt reduction -> freeze case-specific model and response
```

Cases A and B need no simulation. Reusing an OP is permitted only when changed
parameter keys are within `{COUT_F, ESR_OHM}`, and circuit, fixture, model,
temperature, corner and all other conditions match. Any other change requires
a fresh OP and must also satisfy the supported-input contract. Rebuilding from
that OP uses one stamping path and produces matrices valid off the sampled
grid. Zint recombination is a cross-check, not a replacement for the archived
case-specific model. Case C re-extracts every device value at its new bias.

### `validate`

```text
find frozen manifest -> verify inputs/code and all referenced file hashes
  -> generate reference deck from frozen resolved inputs -> run .ac [validation]
  -> check its bias matches the model bias -> compare -> save and plot
```

`validate` fails if the manifest or a referenced artifact is missing or altered,
or if the requested condition/materials/construction code no longer matches.
Record the prediction hash in the validation ledger entry. A changed model
needs a new prediction; post-reference revisions preserve the original result.

Proposed OP agreement limits are `abs(delta V) <= 1e-6 V + 1e-6*abs(Vop)` and
`abs(delta I) <= 1e-9 A + 1e-5*abs(Iop)`. Confirm these against nominal
repeatability, then freeze them before variants. Compare the same external
nodes and device-current conventions; do not replace the prediction OP with
the reference OP to make the check pass. These limits are not yet validated.

### `all`

This command requires a fresh output folder and `--llm-archive PATH` naming a
complete archived LLM bundle (prompt, metadata, response and identities), checked
before simulations begin:

```text
check inputs and LLM archive -> analyze nominal -> predict and freeze A/B/C
  -> bind archived LLM bundle -> validate A/B/C -> compare LLM anchors
  -> required experiment -> regenerate report data, tables and figures
```

No variant AC runs until every variant prediction is frozen. `all` never makes
a new LLM call, overwrites original evidence or regenerates report prose.
A missing LLM archive is an actionable error. A reproduction is labeled as a
rerun, not a new blind experiment. The first-run LLM call follows the sequence
in section 8.

## 5. Blind-protocol enforcement

| Layer | Mechanism | What it stops |
|---|---|---|
| Deck generation | Commands come from a role allowlist | AC in a prediction deck |
| Deck audit | Checks control blocks, includes and `*#` lines | Hidden commands |
| Run audit | Checks written plot types, fresh files and failure text | Silent ngspice failures |
| Ledger | Hash-linked, append-only `ledger.jsonl` | Detectable inconsistencies in the recorded sequence; not external proof of chronology |
| Freeze | Hash manifest and referenced artifacts before reference; verify before validation | Accidental replacement or mixing of frozen inputs/models/predictions |
| Git | Optional prediction commit before validation | Additional review history; never a runtime prerequisite |

This is a self-attested record, not tamper-proof evidence, and the report should
say so.

The frozen manifest binds the resolved condition, circuit/fixture/PDK,
construction-code identity, OP, G/C/b/c and node ordering, frequency grid/H,
any delivered reduction, approximations and limits. A/B additionally name the
reused nominal OP/model. Check actual referenced bytes, not just the manifest's
own checksum. Canonical input identities exclude run-specific paths/timestamps;
exact file hashes and full run/code provenance are recorded separately.

Hash whole files from a declared prediction-producing set: `config.py`,
`simulate.py` (including deck/OP parsing), `model.py`, `analysis.py` and
`workflows.py`, plus any shared dependency that affects construction. Keep
prediction-time reduction error checks in `analysis.py`. `compare.py`,
`validation.py` and `plots.py` have separately recorded revisions; their changes
do not invalidate unchanged construction artifacts. Reference decks still go
through the hashed `simulate` generator from frozen inputs. Reporting fixes
may recompute metrics from saved arrays without replacing predictions or
claiming a new blind result. Do not use per-function source hashing.

## 6. Output layout

```text
results/run1/
  ledger.jsonl
  environment.json
  nominal/
    inputs.json
    op/           deck, log, parsed values
    model/        G, C, b, c, nodes, units, source table and provenance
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
| `analysis` | Solver residuals, direct versus pole-residue form, external-branch identity, prediction-time reduction gate |
| `compare` | Phase wrap, error metrics and frozen OP agreement thresholds |
| `workflows` / `validation` | Reject missing/altered manifest or referenced files, wrong case/stale nominal model; freeze all variants before AC; OP reuse only for permitted branch changes |
| End to end | Nominal results stay within declared limits |

## 8. Build order

1. `config`, then `simulate` with `.op` and the role gate.
2. `model`, tested on hand-solved circuits, then on the nominal `.op`.
3. `analysis`, reproducing the spike's nominal result.
4. Implement all CLI paths, including `validation.analyze`, `validate`, `all`,
   `compare` and plotting. Exercise ordering/manifest/OP gates using nominal-only
   or synthetic fixtures. Complete these paths before freezing held-out outputs.
5. Resolve each variant, `predict`, and freeze all models/responses/limits.
   Optionally commit the frozen artifacts.
6. Make the fresh tool-free blind LLM call and freeze its complete bundle.
7. Run `validate`, discrepancies and LLM comparison; then the mandatory additional
   experiment and report.

Steps 5 to 7 must stay in this order.

## 9. Extension points

| Change | Where it goes |
|---|---|
| New MOS model or wrapper | `model` device tables and checks |
| New device type | New stamp function in `model` |
| New fixture or topology | Netlist adapter in `model` |
| New supported variant | `conditions.json`, subject to the established topology/options/temperature/corner/band/operating-mode contract |
| New reference metric | `compare` |

`workflows` permits OP reuse only for the explicit output-branch allowlist.
All other parameter changes require a fresh OP, and unsupported device options
or conditions remain errors rather than becoming supported through config alone.

## 10. Implementation status

Steps 1 to 4 of section 8 are implemented in `src/ldotf/`, except as listed.

Interface changes from section 3:

- `parse_circuit(circuit_text, fixture_text, model_text)` returns a `Circuit` of
  devices, fixture elements and merged nets. The model text supplies the wrapper
  resistance expressions.
- `build(condition, circuit, op)` takes that `Circuit` rather than a device list.
- `run(deck, role, out_dir, condition, ledger)` also rejects roles that do not
  apply to the condition: nominal roles need nominal, and `prediction` and
  `validation` need a variant.
- `check_device` adds a runtime series-resistance check against the OP voltage
  drop at every operating point.

All build steps are complete. Not built: the optional `compact.py` and
`reference_pole_check`. `experiment.py` lives outside the frozen construction
identity and reuses `simulate.run`, so it changed no frozen prediction.

Added after the design:

- `ldotf compare-llm` runs `validation.compare_llm(config, archive, out)`, which needs
  the case's reference and writes `comparison.json` and `comparison.png`.
- `ldotf verify` runs `validation.verify_run(config, out)`. It rechecks materials,
  nominal provenance, the ledger, and every frozen file and code hash without
  simulating. Each case needs exactly one freeze, validation start, validation
  simulation and validation finish, in that order and tied to the same manifest.
  It verifies reference deck/raw hashes and the parsed response against raw AC.
- `ldotf experiment` and the body-network diagnostic run only after this completed
  validation check. The load-step model is rebuilt from the verified nominal OP,
  so it cannot silently use a saved model from different conditions.

Added after the blind run, without changing it:

- `whatif.py` reuses a finished run's nominal model. `with_branch` edits the output
  branch in a copy, and `run` writes to a new folder with its own ledger.
- `compare_llm` writes into the archive it reads, so a second bundle stays separate.

The six files in the construction identity are locked. Editing them, even
cosmetically, makes `results/run1` fail verification. Later changes belong in
`compare`, `validation`, `experiment`, `plots` or `cli`, or need a new labeled run.
