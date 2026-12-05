---
creator: captain-nemo
created: 2026-12-05T14:29:38+08:00
commit: f9ecf15162da
type: experiment
claim: "A configurable small-model DSDP Hessian reuse cap may improve full-budget progress while preserving large-model defaults."
status: untested
confidence: medium
evidence:
  attempt: f9ecf15162da
  score_delta: "pending; previous candidate 0.8997802956, full seed 0.9996640391"
  verified: false
based_on: [8311107d1c0e, 3410256c9337, 71c05c20c446]
touched: [src/sdpi/sdpisolver_dsdp.c, src/sdpi/sdpi.c, src/sdpi/type_sdpi.h, src/scipsdp/relax_sdp.c, src/scipsdp/cons_savesdpsol.c, check/test_dsdp_smallreuse.c, check/test_dsdp_warmstart.py]
tags: [dsdp, reuse, warmstart, pending, structural-attempt]
---

# DSDP reuse structural attempt 1/3: real score pending

## Context
Real attempt `f9ecf15162da` follows [cutoff-repair eval 8311107d](eval-2-cutoff-repair.md), which scored 0.8997802956 with 9/10 finite gaps versus the seed's 0.9996640391 and 10/10. It sets a DSDP Hessian reuse cap of 2 only for SDPI models with at most 128 mapped variables. Both the cap and threshold are configurable; `dsdpsmallreuse=-1` or `dsdpsmallmaxvars=0` restores the library default. The commit also includes opt-in warm-start lifecycle repairs and restores the original extra allocation reservation when objective cutoff is disabled. Warm starts and objective cutoff remain off by default.

## Result
| Metric | Full seed | Previous real attempt | This attempt |
|---|---:|---:|---:|
| Official score | 0.9996640391 | 0.8997802956 | pending |
| Finite gaps | 10/10 | 9/10 | pending |
| Two representative local least-squares 600-second gaps | 1.97% / 0.45% (paired off runs) | n/a | 1.90% / 0.31% (paired cap-2 runs) |
| Larger local partition 600-second gap | 1.66% (paired off run) | n/a | 1.66% (cap-2 run) |
| Release and Debug+ASAN targeted tests | n/a | pass | pass |

The local pairs ran concurrently and are not the serial official scores; their absolute values differ from the official seed. Accepted points were checked against original CBF data numerically, and the least-squares incumbents had slight negative PSD residuals within SCIP tolerance; see [residual diagnostic](reuse-primal-residuals.md). No dual bound has been independently certified.

## Mechanism
- DSDP's existing reuse setting is the maximum Hessian reuse within an interior-point iteration. Smaller systems can be cheaper to refactor more often; this is a heuristic, not a universal complexity guarantee.
- Gating by the stable mapped SDPI variable count avoids applying the cap to large main models, while small sub-SCIPs can still use it.
- Direct unit tests check the gate at 128/129 variables, both opt-outs and a configurable alternate threshold. A dynamic tracer verified SCIP's default and override reach DSDP.
- The warm-start fix prevents null dereferences and preserves saved parent solutions for sibling nodes; it is exercised only if the user enables warm starts.

## What did not work
- Blanket cap 2 worsened a larger partition's local full-budget gap and slowed a RIP model, so it was not used as a global rule.
- A local 60-second all-model native screen slightly regressed in aggregate, driven by near-zero RIP duals; it does not predict the full 600-second score.
- The previous real candidate failed to find one partition incumbent by the deadline. The cause is not proven; concurrent local load may have affected it.

## Surprises / open questions
- The cap produced more DSDP solves and fewer penalty solves on the two least-squares local tests; the exact reason remains unmeasured.
- The 128-variable threshold is an engineering heuristic. Its generality beyond the screened families and its best value remain open.
- This candidate does not yet include teammate `71c05c20` Gram rounding, which produced a robust early partition incumbent and a higher official score.

## Next
1. Inspect the full official result and all per-instance logs once graded; verify finiteness and use no concurrent heavy local runs during grading.
2. Conduct structural attempt 2/3 by combining the cap with a reviewed Gram implementation, retaining independent numerical checks and user override.
3. If real performance regresses, test alternate gating or reuse settings in structural attempt 3/3 rather than declaring the whole direction invalid after one run.

## References
- [Reuse experiments](dsdp-reuse-local-screen.md).
- [Primal numerical residuals](reuse-primal-residuals.md).
- [Warm-start crash and repair](../infra/dsdp-warmstart-null.md).
- [Real cutoff-repair reflection](eval-2-cutoff-repair.md).
- [Gram rounding screen](gram-rounding-local-screen.md).
