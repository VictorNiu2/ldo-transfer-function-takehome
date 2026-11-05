# Review of the Codex design work, and first build

Date: 2026-11-04. Scope: the records in `claude-2026-11-04/` and
`architecture-2026-11-04/`, then steps 1 to 4 of the ARCHITECTURE build order.
All simulation here used the nominal condition or synthetic variants whose
values equal nominal. No case A, B or C operating point, AC run or prediction
was produced.

The exchanges in those records were not visible in this working session, so they
were reviewed as documents and their claims were re-tested rather than recalled.

## Claims re-tested

| Claim | Check | Result |
|---|---|---|
| Corrected spike errors | Re-ran `spike.py` and `spike2.py` in the pinned environment | Matched the recorded log |
| Body network effect at nominal | Separate copy of the PDK with `rbodymod=0` | Same 8.009e-5 dB and 6.343e-4 deg; MNA vs that reference 5.4e-6 dB |
| No resistance getters in ngspice 47 | Read the query log | Confirmed for the logged names |
| Wrapper formulas | Read both wrappers | Confirmed, and uniform across all 48 bins of each |
| PMOS `vds` reported positive | Read OP output | Confirmed |
| OP limits proposed but unmeasured | Separate OP and reference decks | Nominal difference was exactly zero in V and I, so the limits are not the constraint |

## Agreed

The core decisions hold up: the full descriptor is authoritative, reduction is
per case with a real DC correction, nominal counts as development validation,
reference data stays out of construction, and the compare/validation file split
removes the conflict between code hashing and later report fixes.

## Gaps found and resolved in code

1. **Runtime resistance check was dropped.** It was recommended in review round
   2 but never reached the design. `model.check_device` now compares the
   external-minus-internal Vds drop with the wrapper value at every OP. All 7
   devices agree at nominal, and giving XINP the PMOS formula is rejected. This
   would have caught the original NMOS bug without any AC run.
2. **Formula values were hand-copied.** They are now parsed from the supplied
   wrapper, and parsing fails if options or `rsh` differ across any bin.
3. **Roles were not tied to variants.** As designed, `nominal_validation` could
   run AC on a held-out variant. `simulate.run` now rejects that pairing.
4. **`cgbo`, `gbd` and `gbs`** are now stamped, as the design required. The
   nominal maximum error moved from 8.50e-5 to 8.02e-5 dB.

## Disagreements and open cautions

1. **Git should not be treated as optional in practice.** The ledger and manifest
   prove internal consistency, but a whole run could be regenerated. A commit
   pushed to the private remote before validation is the only ordering evidence
   an outside reader can check. It need not be a runtime gate.
2. **`simulate.py` is hashed and also generates reference decks.** A reference-deck
   bug found after a freeze would force a labeled re-prediction. The AC path was
   therefore exercised on nominal and synthetic variants first.
3. **Case limits are loose against nominal.** Nominal error is about 0.00008 dB
   against a 0.1 dB limit, so passing says little. Report measured errors, not
   just pass or fail.
4. **Nominal agreement proves less than it looks.** Series resistance and the
   approximations were checked at one bias, after a bug fix found there. Case C
   is the first independent test of the extraction.
5. **XTAIL has the smallest saturation margin** (0.072 V at nominal). It is
   a diagnostic to watch at 30 mA, not a validity gate.

## Build verification

- 124 tests passed at this stage, including hand-solved RC, common-source and
  singular-C cases. The final count is in the report.
- `tools/mutation_check.py` injects 14 deliberate bugs into a scratch copy of the
  source. A first pass was invalid because the baseline had two failing tests,
  so it was discarded. From a clean baseline 12 of 14 were caught, and the two
  survivors exposed real test gaps. New tests catch both, so all 14 are caught.
  This covers those 14 bugs only.

| Nominal result (`ldotf analyze`) | Value |
|---|---|
| Maximum magnitude error | 0.00008 dB near 525 kHz |
| Maximum phase error | 0.00064 deg near 776 kHz |
| Low-frequency H | -0.2008688 ohm, SPICE -0.2008688 ohm |
| Sampled peak | 676.08 kHz, 0.32143 ohm in both |
| Reduction delivered | 2 poles, 0.00010 dB and 0.00062 deg against full MNA |
| Output-branch identity | 6.4e-10 |

## Final code review

Reviewed all source, tests, tools and docs after the blind run, with a linter and a
read-through. No behavior bug was found in the numerical or protocol path.

**Fixed, outside the frozen files:**

- The LLM comparison had been produced by a one-off snippet. `ldotf compare-llm` now
  does it, and adds the missing plot.
- There was no command to check a finished run. `ldotf verify` now rechecks the
  ledger, event order, and every frozen file and code hash without simulating.
- `analyze` and `predict` now print the transfer function, as Task 1 requires.
- `mutation_check.py` now requires a passing baseline first, which would have
  prevented the invalid first pass recorded above. It also gained a mutant for the
  new order check.
- Removed unused imports, an import inside a loop, and a no-op check in the LLM
  script. Tests and tools were reformatted.

**Left alone, because these files are hashed into the frozen predictions:**

| File | Issue | Effect |
|---|---|---|
| `simulate.py` | `field` is imported but unused | None |
| `simulate.py` | `Deck.root` assumes the config sits at least two folders deep | A config directly under the filesystem root raises an unhandled error |
| `simulate.py` | `_fixture_lines` is private but used by `experiment.py` | Style only |
| `model.py` | `kind in "ri" or kind in "vc"` could be simpler | Style only |
| `analysis.py` | `reduce` has a call in its default argument | None: the object is immutable |
| `simulate.py`, `model.py`, `config.py` | `audit_deck`, `parse_circuit` and `resolve` are long | Readability only |

Fix these only in a new, labeled run.
