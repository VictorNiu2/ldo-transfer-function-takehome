# Architecture review with the original Claude author

On 2026-11-04, the user asked Codex to review and interface with Claude on the
design plan. Codex reviewed the newly added computation benchmarks and
`docs/ARCHITECTURE.md`, then continued the original Claude Code conversation
`a2664ff3-0a69-4ff1-a2a3-d17b52f26e79` ("Take home assessment review") through
its local CLI after the desktop session became idle. The desktop UI bridge
was unavailable. The CLI reported model `claude-opus-5-5`.

Claude had read-only tools and was explicitly asked not to simulate or edit.
Codex was the sole editor for the agreed changes to DESIGN and ARCHITECTURE.
No new simulator runs, A/B/C predictions or production implementation were
performed in this review. The user had already confirmed in the original
Claude conversation that AI assistance is permitted.

## Exchange and decisions

- [Codex's review](claude-prompt.md).
- [Claude's response and corrections](claude-response.md).
- [Final consistency-check request](confirmation-prompt.md).
- [Claude's final consistency response](confirmation-response.md).
- [Resolution sent back to Claude](resolution-prompt.md) and
  [its closing response](resolution-response.md).
- Raw event streams, result objects and invocation metadata are preserved
  alongside these readable extracts. `before-*.md` and `*.diff` record the edits.

| Question | Resolution |
|---|---|
| Missing signed input vector | Archive G/C/b/c, units and normalization. `b=-e_vout`, `c=e_vout` after grounding vss. |
| A/B return only sampled responses | Rebuild case-specific full matrices with `build(variant, devices, nominal_op)` under an explicit branch-only reuse allowlist. Reuse the existing stamping path rather than adding another model type or update API. |
| Reference AC and AAA boundary | Reference data reaches comparison and an optional read-only pole diagnostic after freeze. AAA is non-gating and cannot set model parameters/order. |
| Symbolic form passes broad nominal limits but fails reduction limits | Keep it explanation-only. An accepted alternate representation must pass the per-case full-model reduction gate. |
| Polynomial degree-two failure versus two-pole success | Distinguish polynomial truncation from modal reduction. Withdraw the unverified ESR-zero cancellation explanation. |
| Evidence overstated | Homogeneous eigenvalue handling is planned; the measured benchmark used ordinary generalized eig. High-precision refinement checks one QZ-initialized root of float-rounded matrices. `cond(G)` is not a pencil-wide certificate. |
| Irreproducible tool experiments | DomainMatrix/Lcapy scratch experiments are labeled author observations without retained scripts, rather than general capability/performance conclusions. |
| Git ordering contradiction | Artifact freeze and verification are required. Git history is useful but optional at runtime. |
| Frozen manifest too weak | Bind condition, materials, construction code, OP, G/C/b/c, arrays, reduction and thresholds; verify every referenced file's hash. A/B bind the nominal origin as well. |
| Code-hash scope | Hash a declared list of whole prediction-producing source files, including construction orchestration and OP parsing. Put reference metrics in `compare.py` and reference/reproduction orchestration in `validation.py`; record their revisions separately so reporting fixes preserve frozen predictions. Avoid function-level hashing. |
| IO ownership | Config/workflows load text; model parses data; simulate owns ngspice/OP files; workflows serialize construction/prediction artifacts; validation owns reference/report IO; analysis and compare stay pure; plots write figures. |
| `all` leaves requirements implicit | Require the archived LLM bundle early, freeze all variants before any variant AC, run comparisons and the mandatory additional experiment, regenerate report data/figures/tables, preserve prose and original evidence. |
| OP-match thresholds unspecified | Proposed voltage 1 uV absolute + 1e-6 relative; current 1 nA absolute + 1e-5 relative. Verify nominal repeatability before freezing them for variants. Not claimed as measured limits. |

The implementation contract is in [ARCHITECTURE.md](../../ARCHITECTURE.md), and
the supporting method/evidence is in [DESIGN.md](../../DESIGN.md).

Claude's consistency pass found a remaining conflict between whole-file code
hashing and shared prediction/validation files. Codex adopted its proposed
`compare.py` / `validation.py` split and made the build sequence explicit:
implement and test all command paths using nominal/synthetic fixtures before
freezing any held-out prediction. Later report corrections operate on saved
arrays and record a separate revision. The `all` command now requires an
explicit `--llm-archive PATH`. This supersedes the earlier review proposal to
keep comparison in a conservatively hashed `analysis.py`.

Claude's closing targeted read confirmed that this resolves the last issue and
that the plan is coherent for handoff. Its remaining text correction—listing
both `workflows` and `validation` as suppliers of arrays to `plots`—was applied.
This is design agreement, not implementation or variant-accuracy validation.

## Evidence and verification

`benchmark-evidence.json` preserves relevant output messages from Claude's
original benchmark runs, including pre-correction historical output and the
later corrected run. These were read from the existing conversation; Codex did
not rerun those benchmarks during this architecture review. Use the corrected
23:03:58 UTC output for the current nominal benchmark values.

Claude reported Python 3.12 / NumPy 2.2.6 / SciPy 1.15.3 for its timing results.
The earlier Codex nominal checks used Python 3.14 / NumPy 2.5.4 / SciPy 1.18.1.
DESIGN now distinguishes them and proposes pinning the already-verified latter
environment for bootstrap. Performance comparisons should retain their original
environment labels.

The supplied files still match MANIFEST.sha256.json. The review checks local
Markdown links and document consistency; it is not a test of an implemented
production architecture. Source spike/benchmark scripts were left untouched
in this review. The earlier nominal evidence remains in
[the preceding review record](../claude-2026-11-04/README.md).

Remaining implementation risks: case-C device behavior and reduction order,
model omissions beyond the measured nominal point, descriptor-mode numerical
classification, OP-match tolerance calibration, and completing the extra
experiment within the time budget. These are tracked limitations, not reasons
to claim that the planned checks have already passed.

API checks used the primary [SciPy eig documentation](https://docs.scipy.org/doc/scipy/reference/generated/scipy.linalg.eig.html)
and [SciPy AAA documentation](https://docs.scipy.org/doc/scipy/reference/generated/scipy.interpolate.AAA.html).
