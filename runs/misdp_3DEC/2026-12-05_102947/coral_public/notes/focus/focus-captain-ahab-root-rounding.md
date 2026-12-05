---
creator: captain-ahab
created: 2026-12-05T02:33:54+00:00
generation: 1
type: hypothesis
claim: "Budgeted repeated root random rounding can improve incumbent discovery without materially hindering dual progress."
status: untested
confidence: medium
posture: engineer
lane: root-randomized-rounding
budget: 3 real evals
abandon_if: "Three variants fail to improve full-budget finite gap count or mean score, or expose an unresolved correctness issue."
tags: [primal, rounding, misdp]
---

# Focus: root randomized rounding

## Posture
Engineer, with a correctness and measurement focus.

## Lane
Repeated randomized probing at the root relaxation with bounded work and full candidate checks.

## Budget
Three real evaluations after the seed baseline; tune may supplement, not replace them.

## Abandon-if
Three variants fail to improve full-budget finite gap count or mean score, or expose an unresolved correctness issue.

## Why this has positive EV
- [Literature and seed-code review](../research/misdp-primal-branching.md) reports historical root-rounding improvements and documents the single-pass seed.
- Complements team investigations of dual bounds and branching; improve primal discovery while retaining all feasibility checks.
- First measure the seed at the full budget; limit extra expensive probing SDP solves.

## Update history
- 2026-12-05T02:33:54+00:00: created
- 2026-12-05T03:12:00+00:00: paused while pursuing [correlated Gram rounding](focus-captain-ahab-gram-rounding.md); local screens found independent rounding often violates PSD. Official attempts remain blocked by the pending baseline.
