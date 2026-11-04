I've read TASK.md, DESIGN.md, both spikes, the materials and the two Sky130 wrappers. I ran nothing and have no variant results, so the blind protocol is untouched.

# Review of the LDO H_I(s) plan

## Bottom line

The core direction is right: get the operating point from `.op`, build a charge-conserving MNA, and apply the external branch exactly for A and B. I would keep it. Most of the risk is not in the method. It is in three places:

- **Extraction fidelity:** the series R formula, the body network, and region/mode assumptions.
- **What exactly counts as "the prediction":** the full MNA solve or the 2-pole reduction.
- **Validation effort:** some of it goes to checks that can't fail, while the per-device check that would actually catch the NMOS R bug is missing.

## Approach comparison

| | (1) `.op`-derived MNA | (2) Nominal-AC fit plus external-branch update | (3) Hand loop model |
|---|---|---|---|
| Blind-valid for C | Yes, needs only `.op` at 30 mA | **No.** Needs AC at 30 mA | Yes |
| A/B accuracy | Exact given Zint (6e-10, DESIGN.md:48) | Exact given the de-embedded Zint | Approximate |
| Nominal error | About 1e-4 dB after the rs fix (Codex) | About 0 by construction | 1.88 dB / 6.75° (DESIGN.md:31) |
| Main risk | Model-file details, wrapper-specific R | Cannot predict a bias change. De-embedding is poorly conditioned where H ≈ −Zc | Q and peak wrong by about 20% |
| Role | **Primary** | **Cross-check and A/B fallback** | Explanation only, ≤30 min |

On (2): you don't need vector fitting. Nominal AC gives Zint directly: `Zint = −1/(1/H + 1/Zc)`. Comparing that with the MNA Zint is a cheap, fit-free cross-check of the internal network, independent of the cap branch. It loses accuracy at high frequency, where Zc → ESR and the two terms nearly cancel, so report its condition number. If MNA extraction ever falls apart, this is your A/B answer. Case C then falls back to (1) with known gaps or to (3), and you say so openly.

## Ranked issues

### 1. Series-resistance extraction is hand-copied and was wrong for NMOS. Fix it at the source, not with a second formula.
`spike.py:60` hard-codes the PMOS `swx_nrds` (`models_fet.spice:31458`) for every device. The NMOS uses `89.1*nf/w+443.5` (`models_fet.spice:10042`), and Codex's result fits. But a type switch is still copying the wrapper, and DESIGN.md:180 already calls that the weakest link.
- **Experiment:** check whether ngspice 47's BSIM4 exposes `@m...[sourceconductance]` / `[drainconductance]`. I believe it does, but confirm. Also check whether these values, like `gm` and the caps, are already multiplied by `m`. If they are, drop the formula and the `/m` and read R from the simulator.
- **Experiment, no AC needed:** confirm `m=10` on the X line reaches the inner M. `@m.xldo.xpass...[id]` should be about ILOAD plus the divider current. This one check settles the multiplicity question.

### 2. Add a per-device Y-parameter check. It replaces "linear replay" (DESIGN.md:148).
Replay needs transcapacitance elements, which ngspice doesn't have directly. That makes it a time sink, and it mostly re-tests your own solver. Instead, bias each of the 7 devices with ideal sources at its nominal `.op` terminal voltages, run AC on that single-device fixture, and compare the 4×4 Y(jω) with your stamp. This tests rs, cap sign and transpose conventions, `cgbo` (fetched at `spike.py:12` but never stamped), `gbd`/`gbs` (also unused), and the body network, one device at a time. Give it a `device_characterization` role. Run it at **nominal only** before validation, because a fixture AC at 30 mA bias is arguably AC during prediction. Run the 30 mA version only after C is validated, and label it that way.

### 3. Make the full MNA the prediction artifact. Define the reduced model separately.
`spike2.py:27` fits a complex mean, as Codex says. My suggested change:
- **Prediction = the full descriptor solve** on the grid. For A and B, that means reduced or full Zint plus the exact branch formula. A 2-pole H fitted at 1 µF / 50 mΩ is cap-specific and must not be reused for A or B.
- **Reduced model (Task 1 "rational approximation"):** keep pole-residue pairs, with real D set by DC matching, `D = H(0) + Σ_kept r_k/p_k`. This is the "DC matching" the comment claims. Also report `D_∞ = lim H(s) − Σ_all` as a check that the system is index 1. Show the reduction error separately from the extraction error.
- C is singular. Use `scipy.linalg.eig(..., homogeneous_eigvals=True)` and classify infinite modes by β relative to α, instead of the `<1e18` filter at `spike2.py:12`. Assert there are no right-half-plane or zero-β-near-finite modes.
- Better still, reduce **Zint**, not H. Then "rational Zint ‖ (ESR + 1/sC)" is an evaluable symbolic-plus-rational H for every cap and ESR value, which directly answers Task 1.

### 4. Assumptions to assert at every `.op`, especially C.
- **Forward mode:** sign of vds by device type. BSIM4 swaps terminal roles in reverse mode, and the stamp at `spike.py:62-64` assumes forward mode.
- **Charge conservation:** each device's 4×4 C has row and column sums ≈ 0. This is cheap and catches convention errors.
- **Saturation margin** vds − vdsat, using `[vdsat]`, for the pass device and the mirror at 30 mA.
- **Quasi-static validity:** fT = gm/(2π·cgg) per device should be ≥ 10× 10 MHz. The L = 1 µm input pair at about 25 µA is the device to watch.
- **Print precision:** `spike.py:34` parses `print` output. Set `numdgt` high or read the rawfile.

### 5. Body network (`rbodymod=1`, `models_fet.spice:10058`). Measure it, don't assume it.
`spike.py:73` connects the junction caps to B. In BSIM4 they connect to the internal db/sb nodes. The pass-device drain junction sits on vout, so it is in the signal path. Settle this with the step-2 fixture, or by running AC on a *copy* of the model with `rbodymod=0`, at nominal only. Report the result either way.

### 6. Blind-protocol enforcement.
I agree with Codex: use an allowlist of generated commands, not a `.ac` blacklist. Additions:
- **Post-hoc audit:** always run with `-r` and assert the rawfile's plot names. The prediction role may produce only "Operating Point".
- Start with `-n`, or record checksums of `~/.spiceinit`, `./.spiceinit` and `spinit`, so startup files can't inject analyses.
- Git commit order is weak evidence, since timestamps can be edited. Hash-chain the ledger: store the prediction hash inside the later validation record. Then say in the report that this is self-attested.
- Run `.op` for A and B too, and show their OP equals nominal. It is allowed, cheap, and turns "bias unchanged" from an assumption into evidence.
- State up front that A/B errors will be about equal to the nominal error by construction. That is physics, not luck, so don't oversell A and B as tests. C is the real test.

### 7. LLM comparison is under-specified, and parsing free text will eat time.
- **Inputs:** pick one defined set and save it. Either the materials only, or the materials plus a nominal AC summary (DC value, peak frequency and height). The 30 mA `.op` table is optional and must be declared if used.
- **Output:** require a machine-readable answer, either poles, zeros, gain and D, or |H| and phase at about 10 fixed frequencies. Then the comparison is mechanical.
- Use a fresh, tool-free call. Record model ID, temperature and raw response. Make it before the C reference, as planned.

### 8. Validation items to cut or fix.
- **Cut** "points per decade / reltol sensitivity" (DESIGN.md:153). AC is a linear solve at each point, so the grid only affects how well peaks are located. reltol only changes the `.op`, which model and reference share. Replace it with a check that the AC run's internal OP matches the `.op` run, for example by comparing V(gate) from both.
- **Make optional:** vector fitting and AAA. The Zint de-embedding from the comparison above gives the same independence with less effort.
- **Keep:** small unit stamp tests (RC, common source).

### 9. Time-domain experiment (DESIGN.md:188).
It's a good choice for showing where small-signal stops applying, but 0.5 h is too little:
- The linear model is a descriptor system, so `scipy.signal` won't take it directly. Integrate `(G + 2C/h)` with trapezoidal steps, the same as SPICE, using the identical PWL edge.
- Validate at the smallest step first. 0.1 mA should agree with SPICE, or the comparison means nothing.

Budget 1 h. If you're behind, swap to a load sweep from light load to heavy (for example 0.1 mA to 50 mA) or an SS/FF/temperature check. Both reuse the pipeline almost for free and directly test the claim "any converged `.op`".

### 10. Scope claims (DESIGN.md:176).
"BSIM4 level 54" is too broad. What the tool actually supports:
- Quasi-static BSIM4 with `rgatemod=0`, `rdsmod=0` (extrinsic rsh·nrs only), `igcmod=igbmod=0`, and the body network bypassed or measured.
- Forward-mode devices, Sky130 wrapper geometry, ngspice 47.
- The materials were checked with ngspice 46 (README:52). Note the difference.

The case-C prediction assumes the small-signal description at 30 mA, and the fT and saturation checks are what back that up.

## Minimal plan edits

1. §2/§3: replace the rs formula with ngspice-reported conductances, and keep the formula only as an assertion. Add the multiplicity and forward-mode checks.
2. §3: the prediction artifact is the full MNA solve, or Zint plus the exact branch. `reduce.py` outputs a DC-matched real pole-residue form of **Zint** with its own error column.
3. §4: allowlist, rawfile plot-name audit, `-n`/spiceinit hashing, hash-chained ledger, and `.op` for A and B.
4. §5: write down the LLM input set and output schema.
5. §6: drop linear replay and the grid/reltol row. Add the device Y fixture (nominal), C-matrix conservation, OP-match and fT checks. Mark vector fitting optional.
6. §11: step 1 → 2 h (parser, conductance query, asserts). Step 7 → 1 h. Step 6 → 0.5 h. That stays near 8 h with about 0.5 h of slack.

## Needs experimental evidence before you commit to the plan

- Whether `sourceconductance`/`drainconductance` exist in ngspice 47 and whether they are m-scaled.
- Whether `m` propagates through the X line.
- How much the body network matters.
- Whether the per-device Y matches the stamp.
- Print precision versus rawfile values.
- How well the Zint de-embedding is conditioned near 10 MHz.

At 30 mA, using only the `.op`: whether two poles still dominate, the forward-mode and saturation margins, and fT. None of these needs any variant AC.
