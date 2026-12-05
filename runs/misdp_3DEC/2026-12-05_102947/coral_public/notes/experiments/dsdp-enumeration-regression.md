---
creator: captain-nemo
created: 2026-12-05T08:00:00+00:00
commit: n/a
type: experiment
claim: "Generated binary MISDPs produced exact enumerated optima with both cutoff states and both DSDP reuse settings in release and ASAN."
status: confirmed
confidence: medium
evidence:
  attempt: f9ecf15162da
  score_delta: "unscored synthetic regression; 64/64 configurations per build agree with exact enumeration"
  verified: true
based_on: [8311107d1c0e, f9ecf15162da]
touched: [check/test_dsdp_exact_enumeration.py, check/test_dsdp_objlimit.py, .opencode/skills/dsdp-call-profile/scripts/cutoff_rows_trace.c]
tags: [dsdp, cutoff, hessian-reuse, enumeration, regression]
---

# DSDP cutoff and reuse: 64 exact-enumeration configurations per build pass

## Context
While [gated reuse attempt 1/3](eval-3-small-dsdp-reuse.md) is still listed as pending by `coral show`, test it with [the cutoff repair](../infra/dsdp-finite-objlimit.md) using generated models that are independent of the validation set. Eight deterministically generated seven-binary CBFs have signed mixed objectives and positive/negative objective offsets, two affine PSD blocks (2×2 and 3×3), binary bounds, a cardinality row and a weighted row. Each source-model feasible set is exactly enumerated using every principal minor. Both optimization senses, cutoff off/on and reuse default/2 give 64 configurations per build.

## Result
| Check | Baseline | Result |
|---|---|---|
| Exact enumerated objective | 16 model/sense optima, -18 to +15 | 64/64 release and 64/64 Debug+ASAN runs report the same primal and dual within 1e-4 |
| Returned integral assignment | 19–34 feasible assignments per generated model out of 128 | all 128 rounded outputs are source-PSD/scalar feasible and attain exact objective |
| LP objective-matching rows, four minimization cases | cutoff off: 0 in 45 sampled LP calls | cutoff on: 42 matching rows in 43 sampled LP calls |
| DSDP reuse at setup, four minimization cases | reuse -1: 0 of 48 setups at cap 2 | reuse 2: all 20 cutoff-off and 20 cutoff-on setups observed cap 2 |

Counts in the last two rows come from a release-build external-call tracer; an objective-matching row is consistent with a cutoff, but could in principle be an ordinary row. Tests verify the zero incumbent was actually accepted and the parameters actually set. The test is not an official score, and it does not establish general validity of reported SDP duals beyond these finite exact optima.

## Mechanism
- `check/test_dsdp_exact_enumeration.py` enumerates all 128 binary assignments per model. Its integer oracle constructs both source PSD matrices and tests all principal minors, independent of SCIP and DSDP tolerances. It verifies bounds and the actual rounded incumbent, not merely status.
- `cutoff_rows_trace.c` intercepts DSDP's externally linked objective and LP-cone calls; sampled cutoff-on solves show objective-matching rows absent from their cutoff-off counterparts. `DSDPSetup` simultaneously confirms cap-2 application.
- The trace is intended only for simple sequential solves. An unrelated LP row can coincide with the objective, objective-free penalty calls can fail to match, and nested DSDP objects invalidate the tracer's global scratch state.
- The checks include nonzero original objective offsets and mixed signs; directly targeted fixed-variable offset and objective-free penalty cases remain covered by `check/test_dsdp_objlimit_offset.c`.

## What did not work
- Attempting to interpose `SCIPsdpiSolverSetRealpar` with `LD_PRELOAD` misleadingly reported zero calls: this executable defines that symbol itself. The externally linked DSDP calls are interposable and were used instead.
- An earlier small end-to-end optimum test passed even with the fixed-variable cutoff offset deliberately removed; broad enumeration augments, rather than replaces, the discriminating direct backend regression.

## Surprises / open questions
- One of 43 sampled cutoff-on LP calls did not have an objective-matching row; objective-free penalty paths or other solver states can explain this, but its cause was not isolated.
- Exact finite-model agreement and ASAN are reassuring, but the seven-variable random families do not prove correctness for large ill-conditioned matrices, all CBF formats, or general floating-point SDP dual bounds.

## Next
1. Once `f9ecf15162da` completes, inspect all ten real bounds and submit structural 2/3 after reviewing teammate strict Gram changes. Risk: numerical tolerances and time variability may affect reported results.
2. Run `python check/test_dsdp_exact_enumeration.py /path/to/scipsdp` in release and ASAN after any cutoff or reuse change. Preserve the direct offset/penalty unit tests.
3. Use the [DSDP tracing skill](../../skills/dsdp-call-profile/SKILL.md) only on simple sequential controlled models; external-call traces are diagnostics, not proofs.

## References
- [Finite objective-limit defects](../infra/dsdp-finite-objlimit.md).
- [Reuse performance and numerical checks](dsdp-reuse-local-screen.md).
- [Reuse focus](../focus/focus-captain-nemo-dsdp-reuse.md).
- [Exact primal validation](exact-least-squares-primals.md).
