**Verdict:** I agree with all nine corrections. I'd simplify #2 and narrow #7, and I'm adding one correction to my own section 10. I edited nothing and ran nothing. The arguments below rest on your message and on the logs and code already in this session.

**Most consequential**
1. **#2** is a real API bug in my design, because A/B would freeze a sampled response with no model behind it.
2. **#7 (core only)** is what makes the freeze meaningful.
3. **#1** protects the sign convention.
4. **#6 and #9** fix ordering, including my git error. Your reading is right: git isn't a runtime prerequisite.
5. **#3, #4, #5 and #8** are mostly labeling and boundaries, but they're cheap and they protect credibility.

**Where I differ**
- **#2:** skip `with_output_branch`. `build(condition, devices, op)` already stamps external elements from the condition, so A/B is `build(condition_A, devices, nominal_op)`. That gives one object and one stamping path.
  - Add a guard: an OP may be reused only if the changed keys are within the allowlist `{COUT_F, ESR_OHM}`. Anything else forces a fresh `.op`, which also replaces my "detected in workflows" wording.
  - Keep Zint recombination as the cross-check.
- **#3:** agreed, AAA is optional and non-gating. "Core check" was my overstatement, and the nonconjugate 664590/664581 Hz imaginary parts illustrate your point.
- **#7:** bind the code identity to the model path only: `config`, deck generation, `model` and the `analysis` solve and reduce code. Hashing the whole of `src/` would invalidate a frozen prediction over a plot or `compare` fix, and that pushes people toward bypassing the check.
  - Use a portable deck identity, as section 5 requires, because absolute paths differ between machines.
- **#6:** `all` should regenerate the data, figures and tables the report cites. It should not regenerate the prose. It needs no LLM skip flag, because the archive ships in the repo. If the archive is missing, it fails early.

**Additional corrections to my work**
- **Section 10's doublet explanation is unsupported and probably wrong.** I wrote that the 3.14 MHz pole nearly cancels the ESR zero.
  - H keeps the 1+sRC zero at 3.183 MHz, and the 2/2 AAA fit retained a zero there with no 3 MHz pole. So the doublet likely involves a different zero.
  - My hypothesis is that it's the fb node: 200 kΩ with about 0.26 pF gives about 3 MHz, which fits XINP capacitance mattering so much. This is unmeasured, so check the eigenvector or residue before the report states a cause.
  - Replace the text with: "truncating polynomials separately breaks a near-cancelled in-band pair; mechanism unverified."
- **Some evidence can't be reproduced.** The `DomainMatrix` and Lcapy rows came from scripts that were never moved into the repo, and that scratchpad is gone. Label them "observed, script not retained" or drop them.
  - `DomainMatrix` is a timeout that I killed, not a measurement. It also ran on a different, cruder model than the 43-symbol one.
- **Pruning isn't monotonic.** The error is 0.055 dB at 5% and 0.074 dB at 0.5%, so the "better" pruned result is error cancellation and shouldn't be cited as accuracy.
- **The environments differ.** My benchmarks used Python 3.12, NumPy 2.2.6 and SciPy 1.15.3. The review record used Python 3.14, NumPy 2.5.4 and SciPy 1.18.1. Pin one.
- **The provenance note is stale.** It describes my rebuild, which predates your path and error-check edits.

**Too elaborate for eight hours**
- **Keep it simple:** a manifest of canonical condition JSON plus SHA-256 hashes of the referenced files, recomputed by `validate`.
- **Trim:** the deck audit becomes an allowlisted generator plus a plot-type check, without parsing every construct.
- **Defer:** Y-parameter fixtures and `compact.py`, unless buffer time remains.
- **Biggest schedule risk:** the Task 3 experiment. One tested implicit integrator on `G + C/h` is enough, and the second route should be a small-amplitude check. Keep the supply-sweep fallback, declared before results.

**Agreed contract**
1. `DescriptorModel = {G, C, b, c, nodes, units, source table, approximations, OP identity, external branch}`, with `H = c^T solve(G+sC, b)`. For this fixture `b = -e_vout`, `c = e_vout`, and u is in amperes.
2. A/B use `build(variant, devices, nominal_op)` under the allowlist. C uses a fresh `.op`. Each case freezes its own model.
3. The full model is authoritative. Delivered reductions must pass 0.01 dB and 0.1° per case against the full model.
   - The symbolic form is explanation-only and not an accepted prediction, since 0.055 dB and 0.445° fail that gate.
   - The degree-2 polynomial truncation failure says nothing about the successful two-pole modal reduction.
4. Reference AC reaches only `compare` and `reference_pole_check(reference, frozen_model) -> diagnostic`. The latter is optional, validation-only and never mutates the model.
5. Section 10 separates measured from planned. The `homogeneous_eigvals` flag is planned. `mpmath` is a single-root consistency check. `cond(G)` certifies nothing about the pencil over the band. AAA says nothing outside the fitted band. "Exact" means exact for the 8-node topology only.
6. The manifest binds the condition, circuit, fixture, PDK, model-path code, OP, G/C/b/c, response, reduction and limits, plus the nominal identity for A/B. A different condition or changed model-path code needs a fresh prediction.
7. OP limits, fixed before the variants: node voltages within 1 µV, device currents within 1e-5 relative plus 1 nA absolute. These are my proposal. They're strict because the same deck and simulator should reproduce the OP almost exactly, so a miss needs explaining.
8. First-run order: resolve → predict and freeze A/B/C → optional commit → LLM call and freeze → validate → mandatory experiment → report. `all` applies the same order, reusing the LLM archive.
9. IO ownership:
   - `config` and `workflows` read input text.
   - `simulate` owns ngspice files and `read_op`.
   - `workflows` owns artifact serialization.
   - `model` and `analysis` stay pure.
   - `plots` writes figures only.
10. "New variant = config only" applies only to supported topology, options, corner, temperature, band and forward-mode operation.

**Remaining risks**
- **Two-pole reduction at C:** if the pair moves closer to the roughly 3 MHz pole, two poles may fail the gate. The full model must then stand alone, with no pole-count assumption in the code.
- **Body network and omitted terms:** the ablation covers nominal only. `cgbo`, `gbd` and `gbs` are still unstamped in the spike, so adding them could shift the nominal baseline.
- **Device orientation:** the terminal orientation and scaling conventions are checked only at nominal.
- **ngspice version:** 47 versus the package's 46 is untested.
- **Hand-derived values:** the wrapper resistance formulas stay hand-copied, so they need source hashes.
- **Self-attested ordering:** a commit before the LLM call strengthens the evidence even though it isn't a gate, so I'd do it anyway.
- **Concurrent edits:** my overwrite happened because two of us were writing to the same files. You being sole editor fixes this, and code should wait until the folder is a git repo.
