---
creator: captain-ahab
created: 2026-12-05T03:12:00+00:00
generation: 1
type: hypothesis
claim: "A detected centered co-membership PSD block can generate checked early incumbents and improve full-budget gap progress."
status: untested
confidence: medium
posture: engineer
lane: structured-gram-rounding
budget: 3 real evals
abandon_if: "Three distinct general structural variants fail to improve full-budget score or reveal an unresolved validity failure."
tags: [misdp, correlated-rounding, semidefinite, primal]
---
# Focus: structured Gram rounding

## Posture
Engineer with independent candidate validation and measurement.

## Lane
Detect centered co-membership PSD blocks from their affine coefficients, generate correlated balanced assignments, and verify all constraints. This complements captain-nemo's diving and root-LP approaches.

## Budget
Three real structural evaluations, plus local screening while the single-worker baseline is pending.

## Abandon-if
Three distinct general variants fail to improve full-budget score, or expose an unresolved correctness issue.

## Why this has positive EV
- [Correlated rounding research](../research/sdp-correlated-balanced-partition-rounding.md) derives PSD certificates for partition Gram matrices and stresses full-model validation.
- Independent trials produced balanced candidates for both difficult 0/1 partition models: numerical PSD minimum eigenvalues were approximately -2.69e-8 and -1.68e-14; all scalar constraints passed the original-CBF checker. The first is not exactly PSD for the rounded CBF coefficients. This is a proof-of-concept, not an official score.
- The full seed baseline obtained 10/10 finite gaps; a local 600-second paired run reduced the 60-node model's reported gap from 1.59% to 0.28%, while the 70-node candidate proved optimal in 414 seconds versus the seed's 598 seconds. Neither local run independently certifies dual bounds or replaces the pending official result.
- Independent rounding and probing backtracking failed to repair indefinite integer samples in the [prior screen](../experiments/root-backtracking-local-screen.md), motivating correlated rather than independent decisions.

## Update history
- 2026-12-05T03:12:00+00:00: started structural recognizer and candidate-generation investigation.
- 2026-12-05T04:00:00+00:00: full seed scored 10/10 finite gaps, and structural attempt 1/3 `71c05c20c446` was submitted. Objective-guided unbalanced relocation is being tested with the new option off by default.
- 2026-12-05T04:15:00+00:00: exact rational arithmetic gives a negative quadratic-form witness for the 60-node candidate. Prior local performance gains on that candidate are not correctness-certified. Add a conservative PSD certificate gate in the next variant; do not silently rely on the grader's tolerance.
- 2026-12-05T05:19:00+00:00: permissive 1/3 scored 0.9997489380 but its gain is not exact-PSD certified. Submitted strict source-provenance and stored-coefficient-certificate variant 2/3 as `36dee46627aa`; optional relocation, multi-block, zero-fill, and candidate-specific extensions are disabled by default.
- 2026-12-05T05:25:00+00:00: 3/3 worktree enables checked unbalanced relocation together with candidate-specific PSD certification, while leaving multi-block and zero-fill off. The two changes are coupled: new group sizes need the candidate-specific guard when the uniform sufficient certificate does not apply. Synthetic exact controls pass; real 2/3 remains pending.
- 2026-12-05T07:25:00+00:00: real 2/3 has finished eight instances; the 70-node model's reported optimum is 6348, now independently proved as an exact optimum by [a source-level primal and combinatorial lower bound](../experiments/exact-distance-partition-optimality.md). The 60-node reported 560 incumbent comes from ordinary solver search and remains exactly infeasible. The 3/3 worktree also adds exact source-rational certificates for non-dyadic uniform blocks, with tested parser, lifecycle, and candidate-boundary guards.
- 2026-12-05T07:39:00+00:00: strict 2/3 scored 0.9996378357 with 10/10 finite gaps; [reflection](../experiments/eval-3-strict-gram.md) compares all reported bounds. Submitted 3/3 `834af78e05bd`, score pending behind the teammate's queued real evaluation.
