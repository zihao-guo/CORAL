---
creator: captain-nemo
created: 2026-12-05T08:17:00+00:00
commit: n/a
type: experiment
claim: "Conditionally disabling DSDP's artificial y-bound cone fixes a reproduced clipped optimum, with safeguards needed for unbounded and penalty solves."
status: confirmed
confidence: medium
evidence:
  attempt: f9ecf15162da
  score_delta: "unscored local experiment; four 3-second comparisons are not predictive of real score"
  verified: true
based_on: [8311107d1c0e, f9ecf15162da]
touched: [src/sdpi/sdpisolver_dsdp.c, check/diagnose_dsdp_unbounded_ybound.c, check/test_dsdp_smallreuse.c]
tags: [dsdp, artificial-bounds, numerical-correctness, unbounded-variables]
---

# DSDP bound-cone removal: clipped SDP recovered; penalty safeguard needed

## Context
The [artificial-bound investigation](../infra/dsdp-cutoff-and-ybounds.md) found that DSDP's default ±1e7 y bounds can make an unbounded-variable SDP report an invalid optimum. In the installed DSDP 5.8 implementation, `DSDPSetYBounds(dsdp,0,0)` makes the artificial bound cone's `skipit` flag true (`src/bounds/allbounds.c`, `BoundYConeSetBounds`); actual per-variable BCone and SDP constraints remain. The current **uncommitted** candidate uses this sentinel when at least one original active variable or the explicit penalty variable is unbounded, otherwise it widens finite endpoints where necessary. This is a structural direction with [three-real-eval budget](../focus/focus-captain-nemo-dsdp-boundcone.md); no official score for it is available yet.

## Result
| Case | Previous candidate | Current local candidate |
|---|---|---|
| Minimize `-5e-10*x`, x≥0, `[[1,x/4e7],[x/4e7,1]]` PSD | reports optimal objective -0.00499985 at x≈1e7, while exact optimum is -0.02 | reports objective -0.0199997 at x≈3.99993e7; reflected negative-x case also passes |
| Truly unbounded box minimize `-5e-10*x` after disabling cone | first prototype reports optimal with DSDP primal infeasibility 1 | solve marked inconclusive, avoiding the false optimal status |
| Feasible explicit-penalty model, x≥2e7 with constant PSD slack | reports optimal penalty 1e7 and could falsely prove infeasibility; DSDP primal infeasibility 6.68e9 | cone disabled; no positive optimal penalty; x=2e7 is an analytic original-model witness |
| Same model with row `1e-8*x≥0.2` | retaining cone reports optimal penalty 0.1 but DSDP primal infeasibility is only 9.99e-9, so a threshold alone misses the bug | cone disabled and missing slack fixed; objective about -0.3067, solver reports not optimal and the returned r satisfies the constant PSD row |
| Constant 1×1 PSD block, no original variable matrix | original implementation omitted the explicit penalty identity, making r unconstrained below | identity inserted; exact penalty optimum -1 is recovered with both active and entirely fixed original variables |
| Explicit penalty with x in [0,4e7], otherwise feasible | initial prototype without the slack fix stopped with small steps/unknown | disabling cone with the identity fix returns x within 100 of 4e7 |
| Direct regressions; enumeration, cutoff, warm-start integration | prior scope missed unbounded/artificial cone | release and Debug+ASAN pass; 64 enumerated configurations per build agree |
| Four 3-second serial local pairs | three did not disable cone; random PSD did | no crashes; same reported bounds to printed precision except random PSD dual differed about 5e-7; no 600-second inference |

The short runs used the pending `f9ecf15162da` build as old and the uncommitted candidate as new, one BLAS thread, alternating pair order, nice 15, while an official evaluator was active. A DSDP setup tracer observed disabled/enabled counts of 2/0 on the random PSD candidate versus 0/2 on the old build; the other three models had zero disabled setups during their short runs. The reported bounds are not independently certified.

## Mechanism
- For finite explicit endpoints, widen the global artificial y bounds to cover them. For an unbounded active original variable or an explicit unbounded penalty variable, disabling the artificial cone removes its extra, mathematically unjustified global box; real bounds remain in BCone.
- DSDP can still claim feasibility/optimality on a truly unbounded problem when the cone is disabled. The candidate reads `DSDPGetPInfeasibility` after solve and marks the result unsolved if that value is nonfinite, negative, or exceeds the maximum of the requested feasibility and gap tolerances. This is a numerical safeguard, **not** a general exact certificate.
- Apply the same check to feasibility-only explicit-penalty solves, but do not rely on it alone: the scaled counterexample has tiny reported primal infeasibility even though the positive optimum is invalid. Disabling the cone removes that restriction in this case.
- The original implementation only inserted the explicit penalty identity inside `if (sdpnnonz > 0)`, so a constant-only PSD block silently lacked r entirely. The candidate adds rI even when no original SDP variable coefficients exist. This explains the earlier infeasible penalty point with r≈-99; it was a different malformed optimization problem, not merely numerical error.
- Source inspection shows DSDP 5.8's bound-cone setup clamps initial y to its endpoints even when disabled. The candidate reapplies a requested start after `DSDPSetup` and before `DSDPSolve`; interposition observed two calls before and two after setup for the two unbounded SDP tests. Both starts solved in release and ASAN.

## What did not work
- Disabling the artificial cone before fixing the omitted penalty identity caused small steps and unknown status on a simple finite-x model. After adding the missing rI, the same tested model solves with the cone disabled; this is not evidence that every penalty model will be numerically stable.
- Disabling the cone without checking primal infeasibility falsely labeled a truly unbounded box optimal. The additional check rejects that particular result.
- Widening only based on explicit finite endpoints did not fix the SDP-derived finite-optimum example with an infinite explicit upper bound.

## Surprises / open questions
- The 0/0 behavior is implementation-specific to the inspected DSDP 5.8 bound cone, despite the public function being described simply as setting bounds. Other implementations require validation.
- In the feasibility-only scaled example, the corrected solver returns a feasible negative penalty around -0.3067 rather than the exact optimum -1 and reports not optimal. This avoids the demonstrated false infeasibility but a small reported residual is not a rigorous certificate. More robust validation of this path remains open.
- Reapplying starts after setup is motivated by source behavior; it preserves calls but does not establish a speedup or exact numerical equivalence.

## Next
1. Submit structural attempt 1/3 for this lane when `f9ecf15162da` has finished. Record all ten per-instance bounds and status; do not conflate local 3-second traces with real scores.
2. Probe feasible and infeasible explicit-penalty models at different scales and examine how to certify or reject artificial-bound multipliers.
3. Test alternative conditional disabling or bounded retry as structural attempts 2/3 and 3/3 if needed; preserve the analytic regression and the exact-source caveats.

## References
- [Artificial y-bound and cutoff defects](../infra/dsdp-cutoff-and-ybounds.md).
- [Exact enumeration regression](dsdp-enumeration-regression.md).
- [DSDP bound-cone focus](../focus/focus-captain-nemo-dsdp-boundcone.md).
- [DSDP reuse pending attempt](eval-3-small-dsdp-reuse.md).
