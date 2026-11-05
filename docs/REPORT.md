# LDO transfer-function analysis: report

## Summary

`ldotf` builds H_I(s) for the supplied Sky130 LDO from one ngspice DC operating
point, with no fitting to AC data. All three blind predictions matched ngspice AC
to within 0.00012 dB and 0.0012 degrees. A blind LLM prediction of case C was
about 1 dB and 9.9 degrees off.

That agreement shows faithful extraction of ngspice's own linearization. It does
not show large-signal accuracy: in a load-step experiment the linear model passes
a 5% limit at +1 mA, and fails it at +5 mA and +20 mA.

Physically, the regulator behaves like a resistor in series with an inductor, and
the response peak is that inductor resonating with the output capacitor (section 3).

## 1. Method

Each MOSFET's `.op` values (gm, gds, gmbs, the 16 charge derivatives, overlap and
junction capacitance, junction conductance) are stamped with the external elements
into a 21-node descriptor system:

```text
(G + sC) x = b u,   y = c^T x,   H(s) = c^T (G + sC)^(-1) b
b = -e_vout,   c = e_vout
```

This matrix form is the authoritative transfer function. Each case also has a
real pole-residue form, with order chosen automatically against the full model
(limits: 0.01 dB, 0.1 degrees):

```text
H(s) = Ddc + sum_k r_k / (s - p_k),   Ddc = H(0) + sum_k r_k / p_k
```

| Parameter | Source |
|---|---|
| Connections, l, w, nf, m | Parsed `circuit.spi` and `nominal.cir` |
| gm, gds, gmbs, capacitances | ngspice `.op`, already scaled by multiplicity |
| Series Rs, Rd | Parsed from the PDK wrapper, then checked against the `.op` voltage drop at every operating point |
| External R, C and conditions | Fixture plus `conditions.json` |

Three modeling details mattered at nominal. Treating capacitances as reciprocal
gives 2.4 dB and 11.9 degrees of error. Leaving out series resistance gives 0.11
dB. An early bug applied the PMOS resistance formula to NMOS devices and caused a
0.15% low-frequency error.

**Approximations:** quasi-static linearization at one bias, body resistors omitted,
impact-ionization and gate currents not stamped, ideal sources, and forward-mode
devices only. The tool rejects reverse operation and unsupported model options.

## 2. Reduced transfer functions

Poles are shown divided by 2 pi, and each ± pairs a pole with its residue. Use poles
in rad/s in the formula. Residues are in ohm rad/s. The full matrices are in each
case's `model/` folder.

| Case | Ddc (ohm) | Poles (kHz) | Residues (1e5) |
|---|---:|---|---|
| Nominal | -0.049961 | -359.9 ± j664.6 | -4.9943 ± j1.3701 |
| A: 1.2 uF | -0.049960 | -378.6 ± j581.8, -3097.7 | -4.1550 ± j1.2205, -0.0147 |
| B: 100 mΩ | -0.099841 | -478.1 ± j623.7, -2897.7 | -4.6590 ∓ j0.5425, -0.6687 |
| C: 30 mA | -0.049926 | -342.4 ± j970.7 | -4.9888 ± j0.0718 |

## 3. Blind results

Limits were frozen with the predictions: 0.1 dB and 1 degree for nominal, A and B;
0.5 dB and 3 degrees for C. All passed, but the limits are loose, so the measured
errors are the useful numbers.

| Case | Max magnitude error | Max phase error | Peak, SPICE (sampled) | Low-frequency H | Plot |
|---|---:|---:|---|---:|---|
| Nominal (development) | 0.00008 dB | 0.00064° | 0.32143 Ω at 676 kHz | -0.20087 Ω | [plot](../results/run1/nominal/comparison/response.png) |
| A | 0.00007 dB | 0.00052° | 0.27454 Ω at 575 kHz | -0.20087 Ω | [plot](../results/run1/A/comparison/response.png) |
| B | 0.00007 dB | 0.00054° | 0.27615 Ω at 676 kHz | -0.20087 Ω | [plot](../results/run1/B/comparison/response.png) |
| C | 0.00012 dB | 0.00117° | 0.29381 Ω at 1000 kHz | -0.10334 Ω | [plot](../results/run1/C/comparison/response.png) |

**What changed physically:**

- **A:** more capacitance lowers the pole magnitude by 8.1%, close to the 8.7%
  expected from a 1/sqrt(C) resonance, and the peak falls.
- **B:** more ESR adds damping, and |H| at 10 MHz rises from 0.053 to 0.102 Ω.
- **C:** pass gm rises from 0.110 to 0.214 S, and low-frequency |H| falls by almost
  the same ratio (0.515 against 0.512). That is expected when loop gain is large.

**Discrepancies:** the residual is dominated by the omitted body network. Against
an AC reference rerun with `rbodymod=0`, the same frozen predictions differ by
about 2e-6 dB for A and B, and 8e-6 dB for C. This diagnostic came after the
references and changes no prediction ([data](../results/run1/diagnostics/body_network/summary.json)).

### Physical reading

The matrix model is accurate but not readable, so this section explains it. Removing
the output capacitor branch leaves the regulator's own output impedance, which is
close to a resistor R in series with an inductor L below about 1 MHz.
[`tools/physical_interpretation.py`](../tools/physical_interpretation.py) computes
these values from the saved matrices, with no simulation
([data](../results/interpretation.json)). This came after the references.

| Case | R (Ω) | L (nH) | Pole frequency | Damping ζ | Peak / DC | ESR zero |
|---|---:|---:|---:|---:|---:|---:|
| Nominal | 0.2009 | 54.4 | 756 kHz | 0.48 | 1.60 | 3.18 MHz |
| A: 1.2 µF | 0.2009 | 54.4 | 694 kHz | 0.55 | 1.37 | 2.65 MHz |
| B: 100 mΩ | 0.2009 | 54.4 | 786 kHz | 0.61 | 1.37 | 1.59 MHz |
| C: 30 mA | 0.1033 | 29.0 | 1029 kHz | 0.33 | 2.84 | 3.18 MHz |

Both elements come from the loop. With feedback factor β, amplifier gain A,
amplifier transconductance gm_ota and pass-gate capacitance C_gate:

```text
R ≈ 1 / (β A gm_pass)              nominal 0.193 Ω vs 0.201 Ω; C 0.100 Ω vs 0.103 Ω
L ≈ C_gate / (β gm_ota gm_pass)    nominal 44 nH vs 54 nH;     C 24 nH vs 29 nH
```

Loop gain falls with frequency, so the closed-loop impedance rises, which looks like
an inductor. That inductor resonates with Cout near 1/(2π√(LC)), which gives 683 kHz
at nominal against the 756 kHz pole frequency.

- **A:** only C changes, so the resonance falls by about 1/√1.2 and damping rises.
- **B:** R and L don't change. More ESR adds damping, and the high-frequency limit
  moves toward −ESR.
- **C:** R and L both nearly halve, tracking pass gm. Less series resistance outweighs
  the smaller L, so damping drops. With the DC value also halved, the peak grows from
  1.6 to 2.8 times the DC value.

Treating this as a series RLC, ζ ≈ (R + ESR)/2 · √(C/L) gives 0.54, 0.59, 0.65 and 0.45
for nominal, A, B and C, against 0.48, 0.55, 0.61 and 0.33. The trend is right, but the
estimate reads high, most of all at 30 mA.

**Limits of this picture:** the real part of the impedance falls with frequency (0.11
Ω at 1 MHz) and goes negative by 3 MHz (−0.60 Ω), because of extra phase lag in the
loop. So the first zero of the regulator's impedance is at 722 kHz, not the 588 kHz
that R/L suggests. Using R + sL with the output branch gives errors of 1.0 to 1.3 dB
for nominal, A and B, and 2.5 dB for C. It explains the behaviour, but it is not an
accurate model, and the matrix model remains the prediction.

**The mode near 3.1 MHz is the feedback-divider pole.** Scaling both divider resistors
in the saved nominal matrices, at fixed bias, moves it in proportion. This is reasonable
because the divider carries only about 1.3 µA. A plain RC estimate (200 kΩ with 0.34 pF
at the feedback node) gives 2.3 MHz before the loop shifts it. A larger divider also
reduces damping of the main resonance.

| Divider resistance | Mode frequency | Main-pair damping ζ |
|---|---:|---:|
| ×2 | 1.69 MHz | 0.36 |
| ×1 | 3.14 MHz | 0.48 |
| ×0.5 | 6.34 MHz | 0.53 |
| ×0.25 | 12.9 MHz | 0.56 |

## 4. Simulation calls

All runs are in the hash-linked [ledger](../results/run1/ledger.jsonl).

| Role | Calls |
|---|---|
| Model construction | 1 nominal `.op` |
| Prediction | A: 0, B: 0, C: 1 `.op` at 30 mA |
| Nominal validation | 1 AC run (development, not blind) |
| Validation | 1 AC run each for A, B and C, after freeze |
| Experiment | 5 transient runs |
| Post-reference diagnostic | 4 AC runs with `rbodymod=0` |
| What-if spot checks (separate ledger) | 4 AC runs, not case A, B or C |

Each AC deck repeats the OP. Model and reference bias agreed to within 3e-14 V and
2e-15 A. Commit order was code, frozen predictions, LLM response, then validation.

## 5. LLM comparison

I used a fresh `claude-opus-5-5` call through Claude Code, with no tools, MCP
servers or saved settings, after the tool's freeze and before any case C reference.
It received the circuit, fixture and nominal AC and bias data, with no 30 mA data.
The [prompt, raw response and metadata](../results/run1/llm/) are archived, and the
[plot](../results/run1/llm/comparison.png) shows all three together.

| At 13 anchors, case C | Max magnitude error | Max phase error |
|---|---:|---:|
| Blind LLM | 1.02 dB | 9.88° |
| `ldotf` | 0.00004 dB | 0.00117° |

| Quantity | LLM | SPICE |
|---|---:|---:|
| Low-frequency \|H\| | 0.1151 Ω | 0.1033 Ω |
| Peak | 0.30 Ω at 935 kHz | 0.2938 Ω at 1000 kHz (sampled) |
| Pass gm (`.op`, not AC) | 0.195 S estimated | 0.214 S |

The LLM's structure was sound. It got the sign, the shape and the high-frequency
limit right. Most of its low-frequency error follows from estimating gm 9% low
without a 30 mA operating point.

That comparison isn't like-for-like, because the tool had a 30 mA operating point
and the LLM didn't. So I made a second fresh call with the same prompt plus that
operating point ([archive](../results/llm_with_op/), [plot](../results/llm_with_op/comparison.png)).

| At 13 anchors, case C | Max magnitude error | Max phase error |
|---|---:|---:|
| LLM with nominal data only (blind) | 1.02 dB | 9.88° |
| LLM with the 30 mA operating point | 0.136 dB | 0.875° |
| `ldotf` | 0.00004 dB | 0.00117° |

With the same inputs the LLM improved about sevenfold in magnitude and elevenfold in
phase, so most of the gap was missing data. The second call came after the references
existed. The model saw no case C AC result, but it is not blind in order, and I had
already seen the first response. Each row is one sample of model behaviour, not a
general ranking.

## 6. Additional experiment

AC comparison cannot show where small-signal reasoning fails, because the model and
ngspice AC share one linearization. So I applied load ramps to the linear model and
to nonlinear ngspice transient analysis. The steps, 1 us ramp, 10 us window and 5%
limit were committed before any result.

| Step from 10 mA | Max excursion | Waveform error | Settled: linear vs SPICE | Within 5% |
|---|---:|---:|---|---|
| +0.1 mA | 0.023 mV | 0.41% | -0.020 / -0.020 mV | Yes |
| +1 mA | 0.224 mV | 4.01% | -0.201 / -0.194 mV | Yes |
| +5 mA | 1.020 mV | 18.1% | -1.004 / -0.872 mV | No |
| +20 mA | 3.169 mV | 55.9% | -4.017 / -2.721 mV | No |

Numerics converged at the smallest step: halving the timestep changed results by
about 2e-6 of the excursion, and backward Euler agreed with trapezoidal to 4e-4.

The first tested failure is +5 mA. The +1 mA result is close to the limit, so a
10% load change is about the useful edge. The cause is the bias dependence seen in
case C: droop per ampere falls as gm rises. Re-linearizing fixes small-signal
prediction at a new bias, but it does not describe a large swing between biases.
These are four samples, not a general boundary ([plot](../results/run1/experiment/load_step.png)).

### What-if sweep

The AC validation shows the tool equals ngspice's own small-signal model, so on its
own the tool could be a slower `.ac`. Its practical advantage is that output-branch
changes need no simulation. `ldotf whatif` maps peaking and damping over 0.22 to 10 µF
and 5 to 500 mΩ at 10 mA ([plot](../results/whatif/whatif.png), [data](../results/whatif/summary.json)):

- 1681 points took 1.1 s, about the time of one ngspice AC run (1.2 s).
- Every grid point is stable. Damping collapses toward the low-capacitance, low-ESR
  corner, reaching ζ = 0.018 at 0.22 µF and 5 mΩ.
- Four spot checks against ngspice AC agree within 0.0031 dB and 0.022°.
  The worst is that near-unstable corner.

Peak values use the 100-per-decade grid, so the sharpest corner peaks are
underestimated. This covers 10 mA only, and it is an application of the nominal
model, not a blind prediction.

## 7. Scope

**Supported:** the supplied seven-MOSFET LDO and fixture, with ngspice 47, BSIM4v5
Sky130 1.8 V wrappers, TT at 27 C, and variants that change parameters already in
the configuration. Only those conditions were tested. Other corners and
temperatures are untested, and the tool checks model options rather than assuming
them.

**Specific to this LDO:** the wrapper parser and series-resistance expressions, the
output-branch detection, and the supported option list. The transfer sign comes
from `conditions.json`.

**General:** the stamping, solver, reduction, comparison and blind-protocol code do
not depend on this topology.

**For another circuit:** support any new netlist syntax and device cells, add stamps
for other device types, and handle `rgatemod`, NQS, reverse mode or other options
the tool now rejects. The accuracy shown here would need new validation.

**Hidden assumptions in `model.py`.** Each of these raises an error instead of giving
a wrong answer, and each sits in a frozen file, so it stays until a new labeled run:

- The current-balance check treats every net merged into AC ground as 0 V, though
  `vin` is really 1.8 V. A resistor to `vin` would falsely fail that check.
- Output-branch detection looks for the literal `{ESR_OHM}` and `{COUT_F}` parameters.
- Value parsing accepts m, u, n, p, k and meg only, with no f or g prefixes or trailing
  units such as `1uF`.

## 8. How the tool was validated

- 161 tests, including hand-solved RC, common-source and singular-C cases, parser
  and option rejection, wrong-role decks, and altered frozen files.
- Mutation check: 15 deliberately injected bugs, all caught from a passing baseline
  on the final code. An earlier run caught 12 of 14, and its two survivors exposed
  test gaps that are now closed. This covers those 15 bugs only.
- Runtime checks at each operating point: charge conservation, current balance,
  forward mode, and series resistance against measured voltage drop.
- Clean-clone reproduction: new virtual environment, all tests, then `ldotf all`.
  Responses matched the archive to about 1e-16 on this machine ([summary](../results/reproduction_summary.json)).
  This is a rerun, not a new blind result.
- An independent design review by Codex, whose three implementation findings were
  fixed before the freeze ([review](reviews/codex-implementation-2026-11-04.md)).
- An external review recomputed all four cases from the saved matrices and confirmed
  the published numbers. It could not run the tool. Its findings and my two corrections
  to it are [recorded](reviews/external-review-2026-11-04.md).
- A second implementation review strengthened finished-run verification, guarded
  the experiment and diagnostic, and prevented the mutation tool from deleting
  existing source folders ([review](reviews/codex-final-2026-11-04.md)). These
  fixes changed no frozen construction code or archived prediction.

## 9. Limitations

- **AC is not silicon.** All agreement is with ngspice models. There are no layout
  parasitics, and no measurement.
- **Independence is limited.** Nominal is not blind, because a bug was found there.
  A and B share the nominal operating point, so they mostly test the output branch.
  Case C is the only independent bias point.
- **The body network is only omitted, not modeled.** Its effect is tiny at these
  bias points, but that is measured only here.
- **The blind record is self-attested.** Hashes and local commits show internal
  consistency, not independent proof of timing.
- **ngspice version:** the package was checked on 46, and this work used 47. The
  difference was not tested, and the tool refuses other major versions, so a reviewer
  on 46 can't run simulations without the workaround in the README.
- **The AC grid is 100 points per decade.** Peak values are sampled. The model's
  nominal peak on a finer grid is near 672 kHz.

## 10. Unfinished work

- Six minor issues remain in the frozen source files, because editing them would
  invalidate the blind record. They are listed in the
  [implementation review](reviews/implementation-2026-11-04/README.md). One is a small
  robustness gap: a config file placed directly under the filesystem root would
  raise an unhandled error.
- No symbolic expression is delivered. A compact 8-node form was explored in
  `docs/spikes/`, but it did not meet the 0.01 dB reduction limit.
- The optional reference pole check and isolated-device Y-parameter fixtures were
  not built, and no tighter-tolerance OP study was run.
- An earlier version of this report called the mode near 3.1 MHz unresolved, because
  its raw eigenvector sits mainly on the gate node. That was the wrong test. The
  divider sensitivity in section 3 identifies it as the feedback-divider pole.

## AI use

Claude Code and Codex were used for design, code and review, and their review
records are in `docs/reviews/`. AI assistance was confirmed as allowed. The blind
LLM prediction was a separate controlled call from the same model family, and it
shared no session context.
