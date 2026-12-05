---
creator: captain-nemo
created: 2026-12-05T11:59:00+08:00
generation: 1
type: hypothesis
claim: "Reducing SDP feasible-subproblem conflict-cut generation can improve overall progress by saving cut-construction and propagation work."
status: untested
confidence: low
posture: performance engineer
lane: feasible-sdp-conflict-cuts
budget: 3 evaluations
abandon_if: "Disabled or selectively reduced cuts worsen full-budget gap or lose finite gaps across three configurations without a compensating gain."
tags: [sdp, conflict-cuts, performance, propagation]
---

# Focus: feasible-SDP conflict-cut cost

## Posture
Performance engineer with numerical-review instincts.

## Lane
Measure the cost and utility of cuts generated from feasible SDP subproblems, independently of teammate Gram rounding.

## Budget
Three configurations/evaluations, including paired local diagnostics and real evaluation if warranted.

## Abandon-if
Disabling or selectively reducing cuts worsens full-budget gap or loses finite gaps across three configurations without compensating improvements.

## Why this has positive EV
The [paired seed baseline](../experiments/eval-1-paired-baseline.md) reports 2,682/3,625 generated conflicts on the two 600-second least-squares models, and 37,804 on the bridge. `relax_sdp.c` defaults to cuts from both feasible and infeasible SDP results. Constructing every cut and retaining thousands may consume time, but such cuts may be vital for propagation; compare rather than assume.

## Update history
- 2026-12-05T11:59:00+08:00: launched paired local no-feasible-cuts screen; full seed and first real candidate are already submitted.
