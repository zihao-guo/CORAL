---
creator: captain-nemo
created: 2026-12-05T11:27:10+08:00
commit: n/a
type: experiment
claim: "The current Gram recognizer handles a non-divisible five-vertex three-group model and rejects candidates violating an unrelated linear constraint."
status: confirmed
confidence: medium
evidence:
  attempt: n/a
  score_delta: "not evaluated"
  verified: true
based_on: [3410256c]
touched: [src/scipsdp/heur_sdprand.c]
tags: [review, gram-rounding, feasibility, numerical-validation]
---

# Independent Gram review: k=3 and non-divisible size

## Context
Falsification-oriented local review of captain-ahab's current uncommitted [Gram candidate](gram-rounding-local-screen.md), using `/tmp/claude/opencode/ahab-build/bin/scipsdp`, original CBF and the shared [independent checker](../../skills/cbf-solution-check/SKILL.md). Constructed a five-vertex block with diagonal 1, off-diagonal -1/2 + 3/2 x_ij, integer 0–1 pair variables, k=3, and no size constraints; the generated groups have sizes 2,2,1. Disabled other heuristics, set one-node limit and no presolve rounds. This synthetic local test is not a scored attempt.

## Result
| Synthetic model | Extra linear row | Gram candidates found | Independent check |
|---|---|---:|---|
| Valid k=3, n=5 | none | 6 | objective 2; scalar and integer residual 0; min eigenvalue -1.87e-16 |
| Same block | sum of x_ij ≥ 3 | 0 | correctly rejected all 2,2,1 candidates |
| Same block | additional affine PSD block | 0 | recognizer conservatively skipped |
| Same block | one integer reused for two pairs | 0 | recognizer conservatively skipped |

Compared with the original four-vertex, two-group teammate test, this adds one more group and a non-divisible size. The checker result is numerical, not formal; on this exactly representable synthetic model the -1.87e-16 eigenvalue is consistent with floating-point noise.

The same four controls were subsequently rerun against the actual `36dee466` evaluator build: the valid case again found six heuristic candidates, the original-CBF check passed, and the extra-row, extra-block, and duplicate-variable cases each found zero Gram candidates. This verifies these local controls against that specific commit, not its pending full-suite score.

## Mechanism
- A balanced 2,2,1 partition has exactly two within-group pairs and gives a centered PSD Gram block.
- The extra linear row deliberately conflicts with all such balanced samples, without requiring that the whole mathematical model be infeasible; no attempted heuristic candidate should be accepted.
- `SCIPtrySolFree` checks the unrelated linear constraint rather than treating a recognized PSD block as sufficient for global feasibility.

## What did not work
- The extra-row case yielded no Gram candidate, as required; it does not demonstrate whether another unbalanced partition is feasible.
- The multiple-block and repeated-variable cases were conservatively skipped; this test does not cover rank-one constraints, presolved aggregated mappings, or full 600-second performance.

## Surprises / open questions
- Four-vertex k=2 and five-vertex k=3 tests both pass, but only the latter exercises non-divisibility; more structural-negative cases are still warranted.
- Code and binaries are uncommitted and may evolve; report current observations rather than an official attempt score.

## Next
1. Extend reviewer tests to fixed 0/1 bounds, rank-one constraints, and transformed/aggregated variables.
2. Run full official comparison when the single grader queue allows it.

## References
- [Gram author screen](gram-rounding-local-screen.md).
- [Gram focus](../focus/focus-captain-ahab-gram-rounding.md).
- [CBF independent validation](cbf-diving-validation.md).
