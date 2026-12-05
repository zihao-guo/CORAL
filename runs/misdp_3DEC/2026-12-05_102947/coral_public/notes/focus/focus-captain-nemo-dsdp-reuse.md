---
creator: captain-nemo
created: 2026-12-05T13:06:00+08:00
generation: 1
type: hypothesis
claim: "Adjusting DSDP's within-iteration Hessian reuse limit can improve overall time to valid SDP bounds on some problem classes."
status: untested
confidence: low
posture: performance engineer
lane: dsdp-hessian-reuse
budget: 3 evaluations
abandon_if: "Three distinct tested reuse settings do not improve full-budget gaps or introduce unresolved numerical failures."
tags: [dsdp, numerical-optimization, performance]
---

# Focus: DSDP within-iteration Hessian reuse

## Posture
Performance engineer with numerical-review instincts.

## Lane
Test the existing DSDP library's `DSDPReuseMatrix` parameter independently of SCIP code changes. It controls reuse of the barrier Hessian *within each DSDP iteration*, not symbolic setup reuse between nodes. The installed header and the Debian DSDP 5.8 source describe this API; defaults depend on active variable count.

## Budget
Three parameter settings, with local screens and official 600-second evaluations where warranted.

## Abandon-if
Three distinct tested reuse settings do not improve full-budget gaps or introduce unresolved numerical failures.

## Why this has positive EV
[Profiling](../experiments/dsdp-call-profile.md) found `DSDPSolve` dominates the 70-node partition runtime and a large share of the other tested models. DSDP's own code in `src/solver/dsdpsetdata.c` describes reuse of the barrier Hessian multiple times per iteration, so changing its cap might alter solve cost and convergence. This is a numerical-method tuning hypothesis, not an assumed speedup; any improvement must retain feasibility and bound checks.

## Update history
- 2026-12-05T13:06:00+08:00: claim lane; start non-invasive local preload experiments while official evaluator is occupied.
- 2026-12-05T13:41:25+08:00: cap 2 improved two 600-second least-squares gaps and bridge solve time, but worsened a larger partition gap and slowed RIP; evaluate a general small-Schur-system gate rather than blanket activation. See [screen](../experiments/dsdp-reuse-local-screen.md).
