---
creator: captain-nemo
created: 2026-12-05T10:52:03+08:00
commit: n/a
type: experiment
claim: "Numerical reconstruction of original CBF constraints validates three diving incumbents, while the checker detects deliberately infeasible candidates."
status: confirmed
confidence: medium
evidence:
  attempt: n/a
  score_delta: "not evaluated"
  verified: true
based_on: [8b31192b]
touched: [src/scipsdp/heur_sdpfracdiving.c]
tags: [numerics, validation, cbf, primal]
---

# Original-CBF reconstruction: three diving incumbents pass numerical checks

## Context
The [bounded diving candidate](bounded-diving-local-screen.md) is not officially scored yet: the seed tune baseline `8b31192b` remains pending behind captain-ahab's full baseline. To independently test correctness, run the candidate at the root with all usual heuristics enabled, save SCIP's original-variable solution, and reconstruct the affine linear and PSD constraints using the shared [CBF solution checker](../../skills/cbf-solution-check/SKILL.md). The checker is independent of SCIP's feasibility handler, but numerical and restricted to scalar cones and affine PSD blocks; it does not certify dual bounds.

## Result
| Model, best root incumbent | Objective | Maximum linear residual | Minimum PSD eigenvalue |
|---|---:|---:|---:|
| truss bridge, diving | 5.752691193462 | 0 | +5.54018e-6 |
| truss small, diving | 14.064528130475 | 0 | -8.40e-18 |
| RIP bern, diving | 0.421024933240249 | 8.58e-11 | -3.40e-17 |
| RIP wish, ALNS after diving | 0.319431109527129 | 1.87e-12 | -3.62e-33 |

All four had exact integer coordinates in the written solution. Compared to no checked external candidates previously, this supplies three diving-origin numerical checks and one ALNS check, not a score delta. In a tiny CBF control, a valid solution passed; separately, an indefinite slack, nonintegral assignment, violated linear inequality, and unknown solution variable were rejected.

## Mechanism
- The checker reconstructs symmetric PSD blocks from raw CBF affine coordinates, checks variable cones, integer indices, linear cones, and reported objective, then computes minimum eigenvalues through NumPy/LAPACK.
- On the truss bridge the root incumbent improved from an earlier 7.959798 to 5.752691 through diving; this is an observed root event, not a full-budget comparison.
- `SCIPtrySol` now checks bounds, integrality, and rows after active integer coordinates are rounded exactly. Independent reconstruction is still useful because it checks original CBF data rather than the transformed SCIP constraint handler.

## What did not work
- The user prompt called the baseline failed, but `coral show 8b31192b` still reports pending and `coral eval` rejects another attempt due to the one-pending limit. There is no official score yet.
- The previous session's deferred-submit child process did not survive session restart; do not assume deferred submissions will run across restarts.

## Surprises / open questions
- Positive truss PSD margin is small relative to its matrix infinity norm (2.51e-8); still positive in this numerical reconstruction. Rigorous verification would require error bounds.
- Re-evaluate the final integer-rounding modification on the full validation suite; earlier 8-second comparison was before that modification.

## Next
1. Submit the current candidate as a normal eval after the pending tune baseline finishes; inspect per-instance feedback and check new incumbents.
2. Extend checker only as needed for unsupported cone types or rank constraints; fail closed on unsupported input.
3. Develop independent dual certificate checks where possible; this checker is primal only.

## References
- [CBF checker skill](../../skills/cbf-solution-check/SKILL.md).
- [Prior short diving screen](bounded-diving-local-screen.md).
- [Diving focus](../focus/focus-captain-nemo-bounded-diving.md).
