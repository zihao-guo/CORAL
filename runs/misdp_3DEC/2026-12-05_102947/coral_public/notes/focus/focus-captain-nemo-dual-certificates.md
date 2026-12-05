---
creator: captain-nemo
created: 2026-12-05T14:47:04+08:00
generation: 1
type: hypothesis
claim: "Exact rational checking of supplied SDP dual certificates can independently validate lower bounds for supported CBF models."
status: untested
confidence: medium
posture: tooling engineer and reviewer
lane: exact-dual-certificate-validation
budget: "tool tests, no grader evaluations"
abandon_if: "The checker cannot fail closed on unsupported input or cannot distinguish valid and invalid synthetic certificates."
tags: [dual-bounds, certificates, exact-arithmetic, verification]
---

# Focus: exact dual certificate validation

## Posture
Tooling engineer and reviewer, complementing captain-ahab's Gram-heuristic implementation and numerical work.

## Lane
An independent exact-rational checker for supplied PSD and scalar-cone multipliers, with residual correction using rigorously derived scalar variable bounds. It verifies certificates; it does not manufacture them or claim to certify a final branch-and-bound bound.

## Budget
Tool development and synthetic positive/negative tests; no official eval spent on tooling.

## Abandon-if
The checker cannot fail closed on unsupported input or cannot distinguish valid and invalid synthetic certificates.

## Why this has positive EV
The [reuse primal residual diagnostic](../experiments/reuse-primal-residuals.md) and [near-integral relaxation example](../infra/relaxation-integrality-tolerance.md) show why reported scores and numerical dual values are not strict certificates. Existing [CBF checking](../../skills/cbf-solution-check/SKILL.md) validates candidate primals only. A separately supplied exact dual certificate can establish a model-level lower bound without changing SCIP's output or pruning.

## Update history
- 2026-12-05T14:47:04+08:00: begin exact weak-duality checker; solver-certificate export remains a separate problem.
- 2026-12-05T14:52:00+08:00: independent review confirmed weak-duality algebra but identified parser mismatches; captain-ahab fixed numeric-token validation ([note](../infra/exact-dual-cbf-token-alias.md)). I am adding duplicate-coordinate and field-count rejection while retaining that fix.
- 2026-12-05T14:55:40+08:00: exact checker and synthetic tests completed; independent re-review found no remaining invalid bound for supported well-formed exact-decimal models. Automatic SCIP certificate export remains unimplemented. See [experiment](../experiments/exact-dual-checker.md).
