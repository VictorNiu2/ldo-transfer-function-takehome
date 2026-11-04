# LDO transfer-function tool: refined design

Status: approach reviewed with Claude Code on 2026-11-04; production tool not
implemented. Corrected feasibility scripts and nominal evidence exist. No case
A, B or C operating point, AC reference, or prediction has been produced here.
This review is separate from Task 2's future blind LLM prediction.

Review prompts, raw responses, decisions and reproduction commands are in
[the review record](reviews/claude-2026-11-04/README.md). The previous design is
preserved in [originals/DESIGN.md](reviews/claude-2026-11-04/originals/DESIGN.md).

## 1. Approach and alternatives

Use operating-point-derived modified nodal analysis (MNA) as the primary path.
With the output selector `e`, positive load current leaving vout gives

```text
(G + sC) v = -e * delta_Iload
H_I(s) = -e^T (G + sC)^(-1) e
```

Archive G, C, node ordering, input/output vectors and an evaluator. This is an
evaluable rational representation; a real, compact pole-residue expression is
also delivered when its reduction error meets a separate budget. The full
matrix model is the authoritative prediction, including when reduction fails.
Do not invert C: it is singular in the nominal spike.

| Approach | Role | Limits |
|---|---|---|
| `.op` → charge-conserving MNA | Primary for nominal and A/B/C | Needs faithful device extraction and explicit supported-model assumptions |
| Nominal AC → de-embedded internal impedance | Optional A/B cross-check or disclosed fallback | Nominal AC alone does not supply a bias model for C; de-embedding can amplify error |
| Hand form `-Zo/(1+T)` | Short physical explanation | Nominal peak and phase errors are too large for the primary prediction |

The primary model does not fit transistor-level reference AC. Its extraction
choices have been checked and refined against nominal AC, so describe nominal
as a development validation, and A/B/C as held-out conditions.

For the optional AC-based alternative, `Zc = ESR + 1/(s*COUT)` and
`Zint = -1/(1/Hnom + 1/Zc)`. Report cancellation using
`(|1/Hnom| + |1/Zc|) / |1/Hnom + 1/Zc|`, and do not interpret an ill-conditioned
frequency region as a reliable internal-impedance measurement. Keep its
artifacts separate from the `.op`-derived primary model.

## 2. Corrected nominal evidence

ngspice 47, TT, 27 C, 100 points/decade from 10 Hz to 10 MHz, 15-digit exported
values, supplied solver tolerances, `-n` to suppress user/local `.spiceinit`.
Values below are reproduced by the corrected spikes, not targets or forecasts.

| Model | Maximum magnitude error | Maximum phase error | Maximum complex relative error |
|---|---:|---:|---:|
| Full MNA: intrinsic C matrix, overlap, junction C, series R | 0.0000850 dB | 0.000657 deg | 1.197e-5 |
| Two-pole H with real DC correction | 0.00010044 dB | 0.00069275 deg | Not separately recorded |
| No series R | 0.107222 dB | 0.716578 deg | 1.322e-2 |
| No junction C | 0.047222 dB | 0.260894 deg | 5.738e-3 |
| Reciprocal capacitors in place of intrinsic C matrix | 2.360094 dB | 11.855522 deg | 0.2477 |
| Hand loop form | 1.886998 dB | 6.750582 deg | Not used for prediction |

The full-model low-frequency value is approximately -0.20086875 ohm, versus
-0.20086882 ohm in SPICE. Both sampled peaks occur at 676.083 kHz, with heights
0.3214326 and 0.3214349 ohm. The old 661 kHz value used a coarser 50/decade grid;
that grid difference is not evidence of a physical peak shift.

The original 0.15% low-frequency discrepancy was mainly a bug: every MOS used
the PMOS wrapper's series-resistance formula. Correct formulas, with w in um:

```text
NMOS: Rs = Rd = (89.1*nf/w + 443.5) * (0.14/w) / m
PMOS: Rs = Rd = (361*nf/w + 1489) * (0.14/w) / m
```

These are specific to the supplied wrappers. XPASS has approximately 0.08390
ohm on each side. A nominal `.op` confirms inner-device `m=10` and
`id=0.0100013372323 A`, consistent with load plus divider current. Queries for
`gsource`, `gdrain`, `sourceconductance`, `drainconductance`, `rs` and `rd` all
failed on this build. Retain verified formulas with source hashes; do not plan
around an unavailable public getter.

Nominal-only ablation on a copied PDK (`rbodymod=0`) changed reference AC by at
most 0.00008009 dB / 0.00063434 deg. MNA versus that modified reference differs
by 0.0000054 dB / 0.000029 deg. This supports omitting the body network at
nominal, and explains most of the residual error. Both decks recomputed their
own DC point; this is a model ablation, not a fixed-bias Jacobian experiment.
It does not establish the approximation at 30 mA. Supplied materials were not
modified.

## 3. Extraction contract and scope

Initial support is the supplied seven-device Sky130 1.8 V LDO and fixture,
with ngspice 47's BSIM4v5 models, configured TT/27 C conditions, and the three
specified parameter changes. Their accuracy is unverified until Task 2 runs.
This is not general support for every level-54 MOS model or arbitrary netlist.

Read the circuit and fixture named by `conditions.json`; accept an explicit
`--circuit` override as well. Parse the small supported netlist form to derive
connections and l/w/nf/m, rather than retaining the spike's hard-coded device
table. Reject unsupported constructs or topology changes explicitly.

Every model artifact includes a human-readable parameter-source table:

| Parameter | Source |
|---|---|
| Device connections, l/w/nf/m | Parsed circuit and resolved wrapper instance |
| gm/gds/gmbs, charge derivatives, overlaps and junction terms | Saved ngspice OP, with units and multiplicity convention |
| Extrinsic Rs/Rd | Polarity-specific supplied wrapper formulas and their hashes |
| External R/C, supply, reference, load, bias, corner and temperature | Resolved fixture plus nominal config and one variant's overrides |
| Pole/residue/Ddc values | Numerical reduction of the archived full model; never reference-AC fitting |

The numerical core can stamp R, C and controlled currents. The fixture adapter
resolves ideal supply/reference sources to AC ground and merges VJOIN nodes.
Arbitrary floating ideal voltage sources require proper MNA branch-current
unknowns; do not claim that support based on this spike alone.

At each construction/prediction operating point:

- Save node voltages, device currents, `gm/gds/gmbs`, all 16 intrinsic charge
  derivatives, overlap/junction capacitances, `gbd/gbs`, `m/nf`, terminal bias,
  `vdsat`, model version and active options. Check required fields and finiteness.
- Record the scaling convention. Exported small-signal values already account
  for multiplicity; do not multiply them by m or nf again. The wrapper-derived
  extrinsic resistance divides by m once. Preserve micrometre/metre conversions.
- Check current balance and each device C matrix's row/column sums before
  removing grounded terminals. Do not symmetrize a non-reciprocal C matrix.
- Check forward terminal orientation using external voltages and documented
  simulator conventions. PMOS `.op` vds is normalized in this build; an extra
  polarity conversion can be wrong. Reject reverse operation until its
  drain/source permutations and controlled-source signs are implemented.
- Record saturation margins as diagnostics. Triode operation does not itself
  invalidate BSIM small-signal linearization. A gm/(2*pi*cgg) estimate is not a
  universal validity threshold and must not be used as a hard pass/fail gate.
- Require the supported QS/gate/leakage/resistance options: `acnqsmod=0`,
  `trnqsmod=0`, `rgatemod=0`, `rdsmod=0`, `igcmod=igbmod=0`. The supplied
  `rbodymod=1` network is explicitly approximated by tying intrinsic body nodes
  to the external body; the nominal ablation bounds only nominal error.

The spike currently also omits `cgbo` and the tiny `gbd/gbs` conductances despite
reading them. Stamp these in the production baseline; do not silently declare
all four-terminal terms complete. Retain impact-ionization/leakage omissions
as explicit approximations, with diagnostics if they cease to be negligible.
Saturation alone cannot establish that these omissions are harmless.

Another circuit needs an adapter/parser, correct source handling, matching
model conventions, and new validation. NQS, gate/body networks, reverse mode,
other device families, corners and temperature changes need additional work.

## 4. Full model, reduction and parameter changes

A/B do not change DC bias: the ideal output capacitor opens the ESR branch at
DC. Reuse the full internal network, without the external ESR/capacitor branch:

```text
Zint(s) = e^T (Gint + s*Cint)^(-1) e
H(s; R,Cout) = -1 / (1/Zint(s) + 1/(R + 1/(s*Cout)))
```

Nominal recombination agrees with the direct solve to 7.018e-10 relative.
Use this identity as a structural check, not as independent evidence that the
transistor stamps are correct. A/B errors can differ from nominal because the
loaded network's conditioning changes. Additional A/B `.op` checks are optional.

C requires a new 30 mA `.op`, complete re-extraction and a new full solve. Never
reuse nominal gm, capacitances or pole locations. No variant AC is allowed
before the corresponding full-model prediction is frozen.

Reduction is per condition. Retain conjugate pairs together and choose a real
DC correction from the full DC solve:

```text
Hred(s) = Ddc + sum_k r_k/(s-p_k)
Ddc = Hfull(0) + sum_k r_k/p_k
```

For corrected nominal, the dominant pair is approximately
`p/(2*pi) = -359.91 +/- j664.59 kHz`, and `Ddc = -0.0499608737379 ohm`.
Maximum two-pole error versus full MNA is 1.498e-5 complex relative. Ddc
represents omitted modes over the intended band; it is neither forced to -ESR
nor asserted to equal the true infinite-frequency feedthrough.

Use scaled descriptor/generalized-eigenvalue methods with homogeneous
(alpha,beta) eigenvalues, residual checks and explicit algebraic-mode handling.
Do not form inv(C), call numerical poles "exact", or use the spike's arbitrary
absolute pole cutoff as a production algorithm. Report instability if found;
do not drop unstable poles to make an approximation appear stable. Keep the
full solve if mode conditioning or reconstruction is poor. Reducing Zint first
is optional and must be checked after loading, where errors can be amplified.

## 5. Prediction order and reproducibility

Use separate generated OP and AC decks/processes. Each run records a role:

| Role | Permitted work |
|---|---|
| `model_construction` | Nominal OP and extraction |
| `nominal_validation` | Nominal AC and declared nominal characterization |
| `prediction` | OP only for changed bias; no simulator needed for A/B |
| `validation` | Variant AC, after matching prediction manifest is frozen |
| `experiment` | Declared extra test, after Task 2 predictions and validation |

Generate role-specific analysis commands from an allowlist. Audit dot commands,
undotted commands within `.control`, include/library dependencies, and `*#`
control lines. Do not pass arbitrary user control scripts to a prediction
process. Run `ngspice -n`, record installed `spinit` and relevant environment,
and audit explicitly written raw plots for allowed analysis types. Do not
assume a `.ac` substring search or `-r` alone enforces this protocol.

Record simulator version, code/material/config hashes, resolved model files,
command, deck, stdout/stderr, exit status, OP artifacts and output hashes.
Require fresh output files, expected plot types and complete finite grids;
ngspice can report analysis failure while returning exit code zero.

Before any variant AC, save the frequency grid, complex prediction, full model,
reduction if present, approximation list and thresholds. Hash that manifest;
the later validation record references it. Keep a hash-linked append-only
ledger. This is a self-attested workflow record, not tamper-proof proof.
Git commits provide review history but are not a runtime prerequisite.

Separate a portable identity for canonical logical inputs/code from the exact
byte hashes of archived outputs and run-specific decks. Record timestamps and
absolute paths as provenance without making them part of the portable input
identity. Numerical reruns may differ across platforms; compare them within
declared tolerances rather than expecting identical output hashes. The archived
first prediction is blind evidence; a later reproduction is not a new blind
experiment. Any post-reference model correction gets a new run directory and
is reported alongside, never in place of, the original prediction.

```bash
ldotf analyze  --circuit materials/ldo/circuit.spi --conditions materials/ldo/conditions.json --out results/run1
ldotf predict  --conditions materials/ldo/conditions.json --variant C --out results/run1
ldotf validate --conditions materials/ldo/conditions.json --variant C --out results/run1
ldotf all      --conditions materials/ldo/conditions.json --out results/fresh-run
```

The condition config resolves circuit/fixture paths relative to its own file.
`all` uses a fresh directory, freezes all A/B/C predictions before obtaining
variant references, and reuses the archived LLM response. It must not require
a new paid LLM call or silently replace the original blind artifacts.

## 6. Validation priorities and metrics

Core checks, in order:

1. Analytic RC and common-source examples verify input sign and controlled-source
   stamping. Verify capacitor conservation and wrapper resistance values.
2. Check normalized backward residuals of `(G+jwC)v=b`; compare direct solve,
   DC-matched reduction and the external-branch identity. Report their limits:
   shared stamps mean these checks do not establish device-model fidelity.
3. Nominal transistor-level AC and the saved ablations test extraction. Add
   representative isolated NMOS and pass-PMOS Y-parameter fixtures if time
   permits, at nominal external biases and with the actual wrapper geometry.
   These compare the terminal stamp after eliminating internal series nodes.
   Never run such AC fixtures at case-C bias during prediction.
4. Freeze then validate A/B/C. Check that OPs used for model and AC reference
   agree; mismatched bias can masquerade as a small-signal-model error.
   This agreement check is required for every reference run, independently of
   whether an optional tighter-tolerance study is performed.
5. Verify the additional experiment and report results even if limits fail.

Use at least 100 points/decade and report the frequency of worst error.
Magnitude error is `20*log10(abs(H/Href))`, phase error is `angle(H/Href)` in
degrees, and complex relative error is `abs(H-Href)/abs(Href)`. Use absolute
error near reference zeros. Report low-frequency value, peak height/frequency
and 10 MHz value. Anchor plotted phase to the negative load-to-voltage DC sign.

| Comparison | Maximum magnitude error | Maximum phase error |
|---|---:|---:|
| Full prediction vs reference: nominal/A/B | 0.1 dB | 1 deg |
| Full prediction vs reference: C | 0.5 dB | 3 deg |
| Reduced vs full model: every delivered reduction | 0.01 dB | 0.1 deg |

Freeze limits before variant validation. These are engineering targets, not
reasons to hide failed conditions. A 100/200-points-per-decade comparison tests
peak sampling, not AC time-integration accuracy. Optional tighter-OP checks
must rebuild model and reference consistently. Vector fitting, general RLC
support and full linear-netlist replay are outside the core time budget.

## 7. Blind LLM prediction

Use a fresh tool-free model call for C, made after the nominal artifacts are
available and before any case-C reference. Give it the task, circuit, fixture,
conditions and a frozen nominal summary. Give it no C OP, tool C prediction,
reference or results from this review beyond declared nominal information.
Archive the prompt, full returned model ID, CLI/API version and settings,
raw response, parser result, timestamp and hashes.

Require JSON containing 13 fixed half-decade frequencies from 10 Hz to 10 MHz,
complex H (real/imaginary, V/A), the load-current sign convention, and short
assumptions, plus estimated peak frequency and magnitude. These anchors are
every 50th sample of the 100-points/decade grid. Include the exact frequency
list in the prompt. Compare those
anchors directly with tool and SPICE evaluations; do not treat interpolation
as additional LLM predictions. If the response is malformed, retain it and
report that limitation rather than silently repairing predictions after AC.
The two Claude design-review calls here do not fulfill this deliverable.

## 8. Additional experiment

Compare finite-rise load changes of 0.1, 1, 5 and 20 mA from nominal bias, after
Task 2. Apply the same declared PWL current waveform to ngspice and the full
linear descriptor system. Start with a 1 us rise time; validate edge/bandwidth
and timestep convergence at the smallest amplitude before interpreting error
at larger amplitudes. Use consistent zero incremental initial conditions and
subtract each model's baseline output voltage.

Integrate the descriptor equation with a tested implicit method, handling
algebraic constraints. A reduced model may be used only after its time-domain
response agrees with the full linear model for this waveform. Band-limited AC
agreement does not justify an ideal-step response at arbitrarily short times.

Predeclare a metric such as maximum waveform error divided by the maximum
absolute SPICE incremental excursion; call 5% a chosen engineering threshold.
Halve timestep and compare the small-amplitude linear result with a second
integration route, such as backward Euler versus trapezoidal, to separate
numerical error from nonlinear error. Report the
first tested amplitude exceeding the threshold, or that none did. Do not claim
a universal nonlinear boundary from four samples. If this cannot be completed,
use a declared supply-headroom sweep with OP/MNA/AC comparisons as the one
additional experiment and document the change before collecting its results.

## 9. Implementation and delivery budget

Keep modules small: `config`, `simulate` (decks/OP/ledger), `model` (adapter and
stamps), `analysis` (solve/reduce/compare), `plots`, and `cli`. Split further only
when actual complexity warrants it. NumPy/SciPy and a plotting library suffice.

| Work | Budget |
|---|---:|
| Environment, manifest, adapter, logged OP/AC execution | 1.5 h |
| Stamps, full model, compact model and nominal outputs | 1.5 h |
| Prediction manifests, A/B/C and archived LLM call | 1 h |
| Reference validation, plots and discrepancies | 0.75 h |
| Core checks and one additional experiment | 1.25 h |
| Report, source attribution and clean-checkout reproduction | 1 h |
| Buffer / targeted device fixtures | 1 h |

Total: 8 hours. Cut optional fitting/replay/general parsing before cutting the
report, extra experiment or reproducibility. Do not chase sub-0.001 dB residuals
when the stated approximation and thresholds already answer the assignment.

Deliver source, pinned dependencies, CLI instructions, transfer representations,
parameters/configs, predictions, reference decks/raw/logs, comparison plots,
LLM artifacts, experiment results and a short report in the private repository.
Sharing/access is a handoff task. The report must explicitly separate completed
work from planned checks and describe unsupported inputs and failure behavior.

Prior-project reuse candidates and literature links remain in the archived
original plan. Inspect code and license/attribution requirements before copying;
no external project code has been reused in this refinement. Literature novelty
claims are unnecessary to the take-home and were not verified in this review.

## 10. Computation and derivation tools

Tool benchmarks ran on the nominal case only, using `spikes/numeric_bench.py`
and `spikes/symbolic_bench.py`. They do not show behaviour at case A, B or C.

| Job | Tool | Nominal evidence | Status |
|---|---|---|---|
| Device linearization | ngspice 47 `.op`, run with `-n` as a logged subprocess | Full MNA errors in section 2 | Core |
| Frequency sweep | `numpy.linalg.solve` | 601 points in 0.006 s | Core |
| Poles and residues | `scipy.linalg.eig(-G, C, left=True, right=True)` with homogeneous eigenvalues | 0.0008 s; cond(G) = 2.6e7 | Core |
| Pole precision check | `mpmath`, 60-digit root refinement | Agrees with QZ to 7.7e-10 | Tests only |
| Independent pole check | `scipy.interpolate.AAA` on reference AC, after that reference exists | 3 terms; poles within about 6 Hz of QZ | Core check, never the model |
| Compact symbolic form | SymPy sparse `ring` with memoized cofactor expansion | 43 symbols in 0.4 s, 60258 + 29564 terms | Optional |
| Physical explanation | Hand analysis, `-Zo/(1+T)` | 1.89 dB, 6.75 deg | Report only |

AAA uses only the reference data and shares no MNA code, so it tests the poles
independently. It also found a 2/2 rational form with zeros near -722 kHz and
-3.18 MHz. Use it for checking, not for building a prediction.

Compact symbolic results, all using 8 nodes, against nominal SPICE:

| Form | Terms (num + den) | Max error |
|---|---:|---:|
| Exact 8-node symbolic | 29564 + 60258 | 0.021 dB, 0.098 deg |
| Truncated to s^3, pruned at 5% per coefficient | 97 + 59 | 0.055 dB, 0.445 deg |
| Truncated to s^3, no pruning | not counted | 0.074 dB, 0.499 deg |
| Truncated to s^2 | not counted | 4.915 dB, 23.677 deg |

- Do not truncate to s^2. A pole near 3.14 MHz nearly cancels the ESR zero near
  3.18 MHz, and truncating the polynomials breaks that cancellation.
- Keep at least XPASS and XINP capacitances. XPASS alone gives 1.82 dB and 6.18
  deg, and adding XINP gives 0.12 dB and 0.61 deg.
- Term pruning uses nominal magnitudes, so a pruned form is valid only near
  nominal. Re-check any compact form against the full MNA at each operating
  point. That needs no AC run, so it is allowed during prediction.
- The full MNA stays the authoritative prediction. Fit the symbolic form into the
  buffer, and cut it first if time runs short.

Considered and not used:

| Tool | Finding |
|---|---|
| ngspice `.pz` | Returned 30 poles, all at tens of GHz or higher, and no zeros. It missed the 756 kHz pair. Tested in one configuration |
| SymPy `DomainMatrix.det` | Stopped after more than 280 s on a smaller 28-symbol model; memoized expansion took under 1 s on it |
| Lcapy | Fast for reciprocal circuits, but rejects a `s*cx` VCCS: non-reciprocal terms would need sensed controlled sources |
| SLiCAP | Not tested; direct stamping already covers the need |
| SymEngine, python-flint | Not tested; not needed at 0.4 s |
| scikit-rf `VectorFitting` | Extra dependency; AAA is already in SciPy |
| python-control, Slycot | Not tested; SciPy covers the descriptor solve |
| AWE, PRIMA | Meant for far larger networks; a direct solve is cheaper at 21 nodes |
| PySpice, spicelib | A logged subprocess suits the deck audit in section 5 better |
| ngspice `.sens` | Not tested; its AC form would be validation-only |

Dependencies: `numpy`, `scipy>=1.15` for AAA, `matplotlib` and `pytest`. Add
`sympy` only with the compact form, and `mpmath` for tests.

Spike provenance: `spikes/spike.py` was accidentally overwritten on 2026-11-04,
then rebuilt from the review record. The rebuilt file regenerates
`nominal-corrected/spike.cir`, `spike_ac.txt` and `spike.py.log` byte for byte.
`spike2.py.log` agrees to about 11 significant digits.
