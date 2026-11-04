# Claude Code / Codex approach review — 2026-11-04

The user requested collaboration with Claude Code to review and refine the
approach. Two actual local Claude Code calls were completed using CLI 2.1.312
and the configured `claude-opus-5-5` model. The first had only Read/Glob/Grep;
the second resumed the same session without tools. Claude did not edit files
or run simulations. Codex evaluated the recommendations, ran nominal checks,
corrected the spikes and revised [the design](../../DESIGN.md).

This record is **design review, not Task 2's blind LLM prediction**. No A/B/C
simulation or prediction was performed. The production tool, its protocol
guard and the assignment's deliverables remain to be implemented.

## Discussion

- [First prompt](round1-prompt.md) and [Claude's first review](round1-response.md).
- [Codex's challenge and measured evidence](round2-prompt.md) and
  [Claude's revised recommendations](round2-response.md).
- `round*-events.jsonl` preserve the raw CLI event streams, and result/metadata
  JSON files record session, model usage, invocation and reported costs. Cost
  accounting on the resumed call may include earlier session usage; do not
  sum the two reported totals as though both were independent charges.
- [Original design](originals/DESIGN.md) and original spikes are retained for
  provenance. Their error values and unresolved-gap explanation are superseded.

The responses are review input, not authoritative conclusions. In particular,
the following disagreements were resolved by evidence or narrower claims.

| Topic | Decision and reason |
|---|---|
| Primary approach | Retain OP-derived full MNA; it predicts bias changes without reference AC. Nominal AC de-embedding is only an optional A/B fallback/cross-check. |
| Direct resistance getters | Claude proposed them, then withdrew the recommendation after all six tested getter names failed. Keep PDK-specific formulas with provenance. An internal-node voltage-drop diagnostic may be useful, but requires leakage/body-current and polarity accounting before becoming a runtime assertion. |
| NMOS resistance | Correct the erroneous PMOS formula applied to NMOS. This removes almost all the original 0.15% low-frequency discrepancy. |
| Reduced model | Full descriptor model remains authoritative; derive real DC-matched, condition-specific compact H. Reduce Zint only if error is checked again after loading. |
| Compact model requirement | Attempt and validate compact forms for every case. Do not let a numerically unreliable compact form replace the full evaluable rational transfer representation; matrix form is still a transfer function. |
| Singular C | Use descriptor methods and validate reconstruction; never invert C or call numerically computed poles exact. Production mode classification remains planned; the spike still uses a magnitude cutoff. |
| Physical validity | Restrict model/version/options and forward orientation. Saturation and gm/Cgg are diagnostics, not universal small-signal validity gates. |
| Body network | Codex independently measured a nominal ablation after the second prompt was sent. Its tiny nominal effect is now measured, contrary to the still-unmeasured status in Claude's second response. No conclusion at 30 mA is claimed. |
| Validation scope | Preserve analytical checks, charge conservation, solver residuals, nominal and held-out comparisons. Nominal device Y fixtures are optional targeted checks; general replay and vector fitting are deferred. |
| Prediction evidence | Generated commands, OP-only analysis checks and a prediction-bound ledger. Distinguish self-attested ordering, immutable first-run artifacts and later numerical reproductions. |
| LLM comparison | A new tool-free call, structured responses at 13 half-decade anchors and a peak estimate, with inputs frozen before case-C AC. Neither review response counts. |
| Circuit-input requirement | Explicitly resolve circuit/fixture from the config, optionally accept `--circuit`, and derive instances/geometry using a small supported parser. The current spike remains hard-coded. |
| Scope/time | Deliver the actual four-case outputs, report and one extra experiment before spending time on generalization or tiny residuals. |

Claude's second response cites original line numbers and repeats questions
about AI permission/repository sharing. The user's request authorized this
design collaboration. Repository publication/access is outside this review;
no approval request or publishing action was made. Disclose AI assistance in
the eventual report separately from its controlled LLM prediction experiment.

## Nominal evidence

The corrected spike uses 100 AC points/decade, 15-digit exported values and
`ngspice -n`; the original used 50 points/decade and lower export precision.
The peak-frequency sampling difference must not be attributed to a physical
change. Recorded versions: ngspice 47, Python 3.14, NumPy 2.5.4, SciPy 1.18.1.

| Check | Result |
|---|---|
| Corrected full MNA vs nominal reference | 0.0000850 dB / 0.000657 deg maximum error |
| Two-pole, real DC-matched H vs reference | 0.00010044 dB / 0.00069275 deg |
| Two-pole H vs full MNA | 1.498e-5 maximum complex relative error |
| All 19 numerically selected finite modes vs full MNA | 4.965e-9 maximum complex relative error; exploratory pole selection, not a general descriptor certificate |
| Full internal-network / capacitor recombination | 7.018e-10 maximum complex relative difference |
| Original vs `rbodymod=0` reference AC | 0.00008009 dB / 0.00063434 deg maximum difference |
| MNA vs `rbodymod=0` reference | 0.0000054 dB / 0.000029 deg maximum error |
| Supplied-file SHA-256 checks | All matched before and after this work |

Detailed outputs: [spike log](spike.py.log), [reduction log](spike2.py.log),
[body ablation metrics](body-ablation.json) and [body ablation log](body-ablation.log).
`nominal-corrected/` contains generated nominal deck, simulator log and AC data.
The OP probe confirms inner pass-device multiplicity/current. The resistance
query log deliberately contains unsupported-parameter errors; it is diagnostic
evidence, not a successful extraction run.

The body ablation only changes `rbodymod=1` to zero in a temporary copy of the
PDK and recomputes the nominal OP for each version. Its generated deck contains
the historical temporary path; use the script below to recreate that copy.
No supplied PDK/model file was edited.

## Reproduce the review checks

From the project root, with ngspice 47 on PATH, create an isolated environment:

```bash
python3 -m venv /tmp/ldo-review-venv
/tmp/ldo-review-venv/bin/pip install numpy==2.5.4 scipy==1.18.1
/tmp/ldo-review-venv/bin/python docs/spikes/spike.py /tmp/ldo-nominal-review materials
/tmp/ldo-review-venv/bin/python docs/spikes/spike2.py /tmp/ldo-nominal-review materials
```

Both commands are explicitly nominal-only development spikes, not the proposed
production CLI. `spike2.py` runs the nominal spike itself. It no longer requires
copying its sibling script into the output directory. Both use separate output
paths and retain simulator logs; generated reference files are recreated and
analysis-error messages are treated as failures even if ngspice exits zero.

To regenerate the archived body ablation comparison (writes review outputs):

```bash
/tmp/ldo-review-venv/bin/python docs/spikes/spike.py docs/reviews/claude-2026-11-04/nominal-corrected materials
/tmp/ldo-review-venv/bin/python docs/reviews/claude-2026-11-04/body_ablation.py
```

## Sources checked during adjudication

The [ngspice control-language tutorial](https://ngspice.sourceforge.io/ngspice-control-language-tutorial.html)
explains undotted analysis commands. Thus `.ac`-only blacklisting is inadequate.
The official project's historical BSIM4v5 [parameter table](https://github.com/ngspice/ngspice/blob/master/src/spicelib/devices/bsim4v5/b4v5.c)
and [ask implementation](https://github.com/ngspice/ngspice/blob/master/src/spicelib/devices/bsim4v5/b4v5ask.c)
distinguish public parameter names from internal enum handlers and show
multiplicity applied to exported gm/charge derivatives. Those online files are
not claimed to be a pinned ngspice-47 source snapshot; the installed-build
probe is the evidence for which getter names work here.
