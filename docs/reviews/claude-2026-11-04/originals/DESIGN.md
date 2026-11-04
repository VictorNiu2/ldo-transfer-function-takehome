# LDO transfer-function tool: design plan

Status: proposed. No tool code exists yet. `docs/spikes/` holds the throwaway
feasibility scripts, and they ran the **nominal case only**. Cases A, B and C
have not been simulated, so the blind predictions are still valid.

## 1. Core idea

Build H_I(s) from `.op` data alone, with no fitting:

1. Run a DC operating point in ngspice.
2. Read each BSIM4 device's small-signal values.
3. Stamp them into matrices G and C, so that `(G + sC) v = b`.
4. Get exact poles from the generalized eigenproblem, then reduce to a compact
   rational H(s).

Because no AC data goes into the model, the nominal AC comparison is a real
test rather than a fit to its own data. The same pipeline covers case C, since
`.op` is the one analysis allowed during prediction.

## 2. Evidence from the spike

Nominal case, 50 points per decade, compared with ngspice 47 AC:

| Model variant | Max error (dB) | Max error (deg) | Peak (model vs SPICE) |
|---|---:|---:|---|
| Full: 4x4 capacitance matrix, overlap, junction, series R | 0.016 | 0.12 | 0.3216 vs 0.3213 ohm, both 661 kHz |
| No junction capacitance | 0.037 | 0.16 | 0.3200 ohm at 661 kHz |
| No series R | 0.107 | 0.72 | 0.3210 ohm at 692 kHz |
| Reciprocal capacitors only | **2.35** | **11.8** | **0.2456 ohm** at 692 kHz |
| Hand form, H = -Zo/(1+T) | 1.88 | 6.75 | 0.2614 ohm at 631 kHz |

What this shows:

- **Non-reciprocal capacitance is essential.** Treating the BSIM4 capacitances
  as ordinary two-terminal capacitors loses about 24% of the peak height.
- **Pass-device series resistance matters.** It is about 0.084 ohm per side and
  explains the -0.84 mV Vbs: `(361*nf/w + 1489) * (0.14/w) / m`. That is the same
  order as the 50 milliohm ESR. Leaving it out shifts the low-frequency value by
  1.2% and the peak by about 30 kHz.
- **The response is second order plus ESR.** Two poles plus a direct term equal
  to -ESR match the full 19-pole model to the same 0.016 dB and 0.12 deg:

  `H(s) = -ESR + r/(s-p) + conj(r)/(s-conj(p))`,
  with `p = 2*pi*(-359.7 kHz +/- j 663.6 kHz)`, so Q is about 1.05.

  The other poles have negligible residues or sit at 249 MHz and above.
- **The external-branch update is exact.** Computing `Zint(s)` without the cap
  branch, then recombining it with `ESR + 1/(sC)`, matches the full solve to
  6e-10. Cases A and B need no new simulation because they don't change the bias.
- **Remaining gaps.** Low-frequency |H| is 0.15% high (-0.20117 vs -0.20087 ohm).
  The body-resistor network (`rbodymod=1`, 50 ohm) is not modeled yet and is
  expected to be negligible below 10 MHz, but that has not been measured.

## 3. Architecture

```text
conditions.json + circuit.spi + nominal.cir
        |
   config.py       load, apply overrides, hash inputs
        |
   decks.py        generate decks; every run tagged with a role
        |
   simulate.py     run ngspice; record version, deck hash, log, role
        |
   opdata.py       parse device values (DC only)
        |
   stamps.py       device -> G, C entries (d', g, s', b + series R)
        |
   mna.py          solve H(jw), poles, residues, Zint(s), external branch
        |
   reduce.py       compact rational H(s); keep poles by in-band contribution
   compact.py      interpretable -Zo/(1+T) form, for explanation only
        |
   compare.py      errors and metrics against reference AC
   plots.py        magnitude, phase, error, pole map
```

Proposed repo layout:

```text
src/ldotf/          modules above, plus cli.py and ledger.py
materials/          supplied files, unchanged, hashes checked at startup
tests/              see section 6
results/nominal/    transfer function, parameters, AC reference, plots
results/{A,B,C}/    prediction/ (committed first), reference/, comparison/
results/llm/        prompt, raw response, metadata, comparison
results/experiment/ additional experiment
docs/REPORT.md      short report
```

### Commands

```bash
ldotf analyze  --conditions materials/ldo/conditions.json
ldotf predict  --conditions materials/ldo/conditions.json --variant C
ldotf validate --conditions materials/ldo/conditions.json --variant C
ldotf all      --conditions materials/ldo/conditions.json
```

- `analyze` builds the nominal model, runs nominal AC, and writes the comparison.
- `predict` may run `.op` only, and writes a prediction with a SHA-256 hash.
- `validate` refuses to run unless a saved prediction exists and is committed
  to git. Only then does it run the AC reference.
- `all` regenerates everything for reproduction.

## 4. Enforcing the blind protocol

Task 2 needs a clear separation of simulation roles, so the code should enforce
it instead of relying on discipline:

| Role | Analyses allowed | Used by |
|---|---|---|
| `model_construction` | `.op` at nominal | `analyze` |
| `prediction` | `.op` only, nothing for A and B | `predict` |
| `validation` | `.ac` | `analyze`, `validate` |
| `experiment` | any | additional experiment |

- `simulate.py` rejects a deck containing `.ac` unless its role allows it.
- Every call is appended to `ledger.jsonl`: role, variant, deck hash, ngspice
  version, timestamp, output hash.
- Predictions are committed before validation, so git history shows the order.
- Thresholds in section 7 are committed with the predictions, so they can't be
  adjusted after seeing the results.

## 5. Task 2 method by case

| Case | Bias change | New simulation for prediction | Method |
|---|---|---|---|
| A: 1.2 uF | None | None | Reuse Zint(s), swap external branch |
| B: 100 milliohm | None | None | Reuse Zint(s), swap external branch |
| C: 30 mA | Yes | One `.op` at 30 mA | Re-extract all devices, rebuild, re-solve |

Case C is the real test. Its prediction will also report saturation margins and
other validity checks from the new operating point.

**LLM comparison:** use case C, because it is the only case that needs real
reasoning about bias. Make one fresh, tool-free call and save the prompt, model
ID, settings and raw response. Run it before the case C AC reference exists, and
give it only the supplied materials plus nominal data. It must not see the
tool's case C prediction or any case C SPICE result.

## 6. Validating the tool

| Layer | Check | What it catches |
|---|---|---|
| Unit | Stamps on RC, RLC and common-source circuits with known answers | Sign and stamping errors |
| Linear replay | Export extracted G and C as a linear R/C/VCCS netlist and run ngspice AC on it | Solver bugs, separately from device values. Non-reciprocal terms need sensed controlled sources |
| Two routes | Compare direct solve, pole-residue form and external-branch form | Reduction errors |
| Independent fit | Fit reference AC with vector fitting or AAA and compare poles | Pole errors, using no MNA code |
| Nominal | Compare to full AC | End-to-end accuracy |
| Blind | Cases A, B, C | Prediction ability |
| Sensitivity | Change points per decade and `reltol` | Reference-simulation error |
| Sign | Confirm H(0) is negative and phase handling is correct | Convention errors |

## 7. Metrics and pre-declared limits

All errors are computed over 10 Hz to 10 MHz on the reference grid:

- Magnitude error in dB, phase error as `angle(H/Href)` so it is safe at +/-180
  deg, and complex relative error.
- Low-frequency value, peak frequency, peak height, high-frequency value.

Proposed pass limits, to be committed with the predictions:

| Case | Max magnitude error | Max phase error |
|---|---:|---:|
| Nominal, A, B | 0.1 dB | 1 deg |
| C | 0.5 dB | 3 deg |

Use at least 100 points per decade, and report the worst-case frequency with
each error.

## 8. Task 3 plan

**Supported:** linear small-signal analysis around a converged DC point, for
BSIM4 MOSFETs (level 54) plus R, C, and ideal V and I sources, in ngspice.

**Specific to this LDO:** node names, the `VJOIN` short, the device-name path,
Sky130 wrapper handling, and the series-resistance formula. The formula is the
weakest part because it comes from the wrapper, not from `.op`. The compact
formula is also specific to this topology, while the MNA core is not.

**Needed for another circuit:** a device list from a general netlist parser,
stamps for any new device types (BJT, diode, other MOSFET levels), and internal
nodes for models with `rgatemod`, NQS or similar options.

**Additional experiment, recommended: load-step transient.** This model should
closely track AC by construction, so a comparison against AC can't show where
small-signal reasoning stops applying. A transient can. Apply load steps of
growing size around 10 mA in ngspice, for example 0.1, 1, 5 and 20 mA, and
compare against the step response from H(s). Report the step size at which
linear prediction fails.

A dropout sweep is the backup option if time allows.

## 9. Reuse from `small signal project`

That project works at behavioral level (R, C, VCCS) with Lcapy and SymPy. The
take-home needs a transistor-level numeric path, so its validation patterns are
more useful than its engine.

| Item | Decision | Reason |
|---|---|---|
| `scripts/crosscheck_ngspice.py` | **Adapt** | Deck, subprocess and `wrdata` flow, independent numeric netlist, and asserted tolerances |
| `claude_proposer.py` | **Adapt** | Fresh, tool-free LLM call with event audit. It is untracked, so copy from the working tree |
| `src/wotrack/verify.py` | **Reuse ideas** | Anchors phase at the DC value, and treats a nominal match as weak evidence |
| `tests/test_cross_validate.py` | **Reuse pattern** | Two independent derivations must agree |
| `src/wotrack/spice.py` | **Small reuse** | `spice_number` is useful. It rejects `X` lines, so it can't parse `circuit.spi` |
| `reproduce.py`, evidence manifests | **Reuse pattern** | One-command reproduction, and exits nonzero on failure |
| `decisions.py`, `predicate.py` | **Reuse idea** | Tracking approximations and their validity conditions |
| `src/wotrack/engine.py` (Lcapy) | **Optional** | Too heavy for 20+ node models, but fine for deriving the compact form. It records a VCCS sign trap |
| `program.py`, `loop.py`, proposers, White-Op files | **Skip** | Sizing loop not needed. White-Op-derived files carry attribution duties |

Credit anything copied in the report, and note that the project has not chosen a
license.

## 10. Research summary

I found no published tool that does this whole flow, based on search summaries
and not on full-paper reading.

| Source | Relevance | Use here |
|---|---|---|
| Electronics 12(1):205 (2023) | LUTs plus a symbolic LDO small-signal solver | Closest published idea. Its LUTs would replace direct `.op` values, which we don't need |
| Electronics 14(17):3448 (2025) | MNA-based symbolic LDO macromodels | Supports the MNA direction |
| US patents 10817631 and 10599799 | Vector fitting LDO impedance from AC | Needs AC, so it can't be the blind path. Useful as a cross-check |
| Politecnico di Torino, EPEPS 2022 | Linearized macromodels sampled across bias | Relevant if we later need bias interpolation |
| White-Op, arXiv 2601.21321 | Separates symbolic reasoning from numeric solving | Same principle as our LLM boundary. Basis of your earlier project |
| Lcapy, SLiCAP | Open-source symbolic circuit analysis | Possible for the compact form only |
| scikit-rf `VectorFitting`, baryrat AAA | Rational fitting | Independent pole check |
| CircuitSense, CIRCUIT | LLM circuit-reasoning benchmarks | Context for the LLM section |
| Shylaja and Rincon-Mora, TCAS-II | LDO loop gain and output impedance | Background for the compact form |

"Analog Design Bench" and its `ota5` task did not turn up in search.

## 11. Build order

| Step | Work | Estimate |
|---|---|---:|
| 0 | Git repo, pinned environment, hash check, ngspice version record | 0.5 h |
| 1 | Port the spike into `decks`, `simulate`, `opdata`, `stamps`, `mna` | 1.5 h |
| 2 | Reduction, compact form, `analyze`, plots, nominal comparison | 1 h |
| 3 | Ledger, `predict`, commit predictions and limits | 1 h |
| 4 | LLM case C prediction | 0.5 h |
| 5 | `validate`, explain discrepancies | 0.5 h |
| 6 | Test layers from section 6 | 1 h |
| 7 | Additional experiment | 0.5 h |
| 8 | Report and clean-checkout reproduction | 1 h |

The total is about 7.5 hours. Steps 3 to 5 must stay in that order.

## 12. Open items and risks

- **Confirm first:** whether AI assistance is allowed for the tool itself, and
  who should get repo access. The materials answer neither.
- **ngspice version:** the package was checked on 46, and this machine has 47.
  Record the version, and note the difference in the report.
- **Compatibility mode:** ngspice prints "No compatibility mode selected". Do
  not add a `.spiceinit` without checking its effect on results.
- **Series-resistance source:** look for a way to read it from ngspice instead
  of copying the wrapper formula.
- **The 0.15% low-frequency gap:** find the cause, possibly `.op` print
  precision, which the spike reads at about 7 digits, or the omitted body network.
- **Case C:** the pole pair moves with bias, so check that two poles still
  dominate rather than assuming it.

## 13. Sources

- <https://www.mdpi.com/2079-9292/12/1/205/html>
- <https://www.mdpi.com/2079-9292/14/17/3448>
- <https://image-ppubs.uspto.gov/dirsearch-public/print/downloadPdf/10817631>
- <https://image-ppubs.uspto.gov/dirsearch-public/print/downloadPdf/10599799>
- <https://iris.polito.it/bitstream/11583/2974434/2/cnf-2022-epeps-lpv.pdf>
- <https://arxiv.org/abs/2601.21321>
- <https://peerj.com/articles/cs-875>
- <https://analog-electronics.tudelft.nl/slicap/SLiCAP_python/slicap_python.html>
- <https://scikit-rf.readthedocs.io/en/latest/api/generated/skrf.vectorFitting.VectorFitting.html>
- <https://www.github.com/c-f-h/baryrat>
- <https://arxiv.org/html/2509.22339v1>
- <https://arxiv.org/abs/2502.07980>
- <https://rincon-mora.gatech.edu/publicat/jrnls/tcasii21psr.pdf>
