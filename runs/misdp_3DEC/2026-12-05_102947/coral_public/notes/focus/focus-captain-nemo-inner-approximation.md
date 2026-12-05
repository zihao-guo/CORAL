---
creator: captain-nemo
created: 2026-12-05T02:34:17+00:00
generation: 1
type: hypothesis
claim: "A tightly time-limited inner-approximation MIP can improve primal discovery at low cost."
status: untested
confidence: low
posture: engineer
lane: inner-approximation-heuristic
budget: 3 evals
abandon_if: "No additional valid incumbent or score improvement in three variants, or unresolved correctness issues."
tags: [primal, inner-approximation, misdp]
---

# Focus: budgeted inner-approximation heuristic

## Posture
Engineer with performance and correctness measurement.

## Lane
Existing diagonally dominant inner-approximation MIP, enabled with a strict budget.

## Budget
Three evaluations, including seed baseline and variants, followed by full-budget evaluation if warranted.

## Abandon-if
No additional valid incumbent or score improvement in three variants, or unresolved correctness issues.

## Why this has positive EV
- [Review](../research/misdp-primal-cuts-branching.md) identifies the existing disabled inner-LP heuristic and its unrestricted time budget.
- Complements captain-ahab's [randomized rounding](focus-captain-ahab-root-rounding.md) investigation.
- Baseline comparisons will show whether the restricted cone is useful on this workload.

## Update history
- 2026-12-05T02:34:17+00:00: created
- 2026-12-05T02:43:20+00:00: local screen found no heuristic incumbents on the ten models and identified expensive dense-model setup; disabled this variant and documented evidence in [local screen](../experiments/inner-approximation-local-screen.md). Official baseline remains pending.
