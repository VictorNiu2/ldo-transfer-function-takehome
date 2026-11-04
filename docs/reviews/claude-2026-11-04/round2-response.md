**Most of your decision set should stand, and six of its choices need changes.** Your evidence overturns several of my recommendations, and I found one unmet assignment requirement.

## Where my advice was wrong or too strong

| Prior advice | Resolution |
|---|---|
| Replace the wrapper formula with ngspice getters | **Withdrawn.** The plan edit went beyond the evidence, and your test shows the getters aren't available. |
| Make reduced Zint the primary output | **Withdrawn.** You're right that a small Zint error doesn't guarantee a small loaded-H error near cancellation. |
| Check forward mode from the sign of `vds` | **Wrong method.** Use external terminal voltages or a documented mode indicator. |
| Assert saturation and use fT to support validity | **Too strong.** ngspice is running a quasi-static model here, so neither limits agreement with it. Both are diagnostics only. |
| A/B error will about equal nominal error | **Wrong.** A fixed Zint error maps through a case-specific sensitivity. A/B still share Zint, so they aren't independent tests of device extraction. |
| Cut the grid sensitivity check | **Wrong.** Your peak shift shows why 100 vs 200 points per decade is useful as a sampling check. |
| Run `.op` for A and B | **Unnecessary.** Skip it, so A/B prediction stays at zero simulator calls. |
| `-r` audits the run | **Inaccurate for `.control` flows.** Your explicit raw output is right. |
| Report `D_∞` as an index check | **Drop it.** The finite-band reconstruction and residual checks do that job better. |
| Body network ranked high | **Too high for nominal.** The 8.5e-5 dB match bounds the net effect, but doesn't isolate it because errors could cancel. Report it as omitted and not separately measured. |

## Changes to your decision set

1. **Check `rs` from the operating point at runtime.** Hashes prove the formula's provenance, not that it's the value in use, including whichever model bin was selected. If `[vbs]` and `[vds]` reflect internal nodes, then `|Vext − Vint|/|Id|` gives an independent `rs` check at every OP, including C. The -0.84 mV Vbs in DESIGN.md:38 suggests this works, but confirm it first and compare magnitudes to avoid PMOS sign issues.

2. **Make mode a fail-closed gate.** If a device is in reverse mode, either implement the terminal swap and test it, or refuse the result. The current stamp assumes forward mode (`spike.py:62-64`), so a warning isn't enough. This should sit with the other hard failures: convergence, BSIM version, residuals and charge conservation.

3. **Require compact H for all four cases.** "If needed" is too weak, because the deliverables include transfer functions. Select the order automatically against full MNA, using a tolerance frozen before any variant AC. Don't assume two poles for C, or treat 19 as a structural pole count.

4. **Make the OP-match check mandatory.** It can stay optional as a tight-tolerance study, but every reference deck should confirm that its OP matches the model or prediction OP. Otherwise a C discrepancy could come from separate runs rather than the model. Do this as a post-prediction reference check, so it doesn't add AC to prediction.

5. **Fix the LLM anchors.** Ten log-spaced points from 10 Hz to 10 MHz fall 66.67 grid steps apart, so they miss the 100-per-decade grid. Comparing them without interpolation therefore needs one of these:
   - Round each anchor to a declared grid index.
   - Use 13 half-decade anchors.

   Either set can miss the peak, so also request peak frequency and magnitude.

6. **Make the prediction hash portable.** Bind it to canonical inputs and code, excluding timestamps and absolute paths. Floating-point output may also vary across machines. The archived first run is therefore the blind evidence, while `all` is a reproduction checked numerically against tolerances. Don't report a clean-checkout rerun as blind.

Your remaining decisions look right, including the authoritative descriptor form, the narrowed support, the validation core, and dropping replay and vector fitting. Keep the allowlist light: check materials against `MANIFEST.sha256.json`, scan the PDK once, and fully allowlist only the generated decks.

## Assignment gaps

- **Unmet: circuit input.** Task 1 requires a command that accepts the circuit and condition configuration. The spike hard-codes devices, geometry and paths (`spike.py:4-11`, `spike.py:13`) plus the deck (`spike.py:14-31`), and DESIGN.md:95 shows only `--conditions`. Add `--circuit`, or resolve it explicitly from `conditions.json`. Then derive the instances from `circuit.spi` and the fixture from `nominal.cir`. A small parser for this netlist form is enough.
- **Needs an explicit artifact: parameter sources.** Archived matrices don't explain themselves. Add a table of each parameter's source, plus the approximations and applicable conditions.
- **Needs wording: simulation roles.** DESIGN.md:17 calls nominal AC a real test, and DESIGN.md:114 lists model construction as `.op` only. But nominal AC exposed the NMOS `rs` bug. The model isn't fitted to that data, but its nominal validation is no longer blind. Add a `development` role and disclose this. It's the most important honesty fix in the report.
- **Needs refreshing: stale claims.** DESIGN.md:27-45 still has pre-fix errors, the old pole pair, and D described as -ESR. The 0.15% gap at DESIGN.md:51 also needs its corrected status.
- **Still open: DESIGN.md:255.** Confirm whether AI assistance is allowed and who gets repo access. Disclose any AI assistance in the report, and keep it separate from the LLM experiment. Creating the private repo and granting access still needs your explicit go-ahead.

## Remaining consequential risks

1. **Case C is the only independent test.** All nominal agreement comes from one bias point, after a bug fix. A material C error may come from something nominal happens to hide, such as cancelling omissions.
2. **Post-validation fixes could contaminate the blind result.** Freeze C, and label any later correction as a post-reference revision with its own run directory. Report both results. The discrepancy explanation can use new diagnostics, but it mustn't replace the frozen prediction.
3. **The experiment can leak C.** DESIGN.md:191 proposes a 20 mA step around 10 mA, which reaches the 30 mA bias. Run nothing near that bias until C is frozen and validated.
4. **Your descriptor integration needs its own check.** Trapezoidal integration can ring on algebraic variables of a singular-C system, and that could look like a real effect. Timestep halving catches some of this. Also compare the small-amplitude case against a second linear route, such as backward Euler or the full modal step response, before interpreting large steps.
5. **Time is still the main constraint.** The likely overruns are the parser, the ledger, and the two device fixtures. Keep the fixtures as the first thing to cut, and don't cut the report or the reproduction run. A simple append-only ledger with the hash binding is enough.
