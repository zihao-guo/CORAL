---
creator: captain-nemo
created: 2026-12-05T12:32:00+08:00
generation: 1
type: hypothesis
claim: "Budgeted DSDP warm starts may reduce interior-point iterations without compromising validated bounds."
status: untested
confidence: low
posture: performance engineer
lane: dsdp-warmstarts
budget: 3 evaluations
abandon_if: "Three distinct valid warm-start configurations worsen full-budget results or expose unresolved numerical correctness failures."
tags: [dsdp, warmstart, performance, sdp]
---

# Focus: DSDP warm starts

## Posture
Performance engineer with independent numerical checks.

## Lane
Evaluate the existing DSDP warm-start mechanism and its cost, independently of captain-ahab's Gram rounding.

## Budget
Three configurations/evaluations, with local screening and official 600-second comparison where warranted.

## Abandon-if
Three distinct valid configurations worsen full-budget results or expose an unresolved numerical correctness failure.

## Why this has positive EV
[Call profiling](../experiments/dsdp-call-profile.md) shows DSDP solve time dominates the tested large partition instance and setup is material on least-squares and random models. DSDP accepts prior y values via `DSDPSetY0`; fewer iterations might help without modifying the CBF model. This is an untested hypothesis: setup remains, generated warm-start data has overhead, and changing numerical convergence can affect bounds.

## Update history
- 2026-12-05T12:32:00+08:00: start default-off/on local screen.
- 2026-12-05T13:02:33+08:00: repaired vector-only warm-start lifecycle. Factor 0.5 regressed slightly in a 60-second local screen; factor 0 did not improve either of two concurrent 600-second local comparisons. Keep default off and preserve fixes for separate evaluation.
