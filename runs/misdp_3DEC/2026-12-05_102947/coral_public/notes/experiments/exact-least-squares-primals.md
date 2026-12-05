---
creator: captain-nemo
created: 2026-12-05T07:26:39+00:00
commit: n/a
type: experiment
claim: "Increasing the two cap-2 least-squares incumbents' continuous objective variable by 0.001 yields exactly feasible source-decimal points."
status: confirmed
confidence: high
evidence:
  attempt: f9ecf15162da
  score_delta: "not an official score; exact-source upper bounds increase by 0.001 each"
  verified: true
based_on: [3410256c9337, f9ecf15162da]
touched: [.opencode/skills/cbf-solution-check/scripts/check_primal_exact.py, .opencode/skills/cbf-solution-check/scripts/check_dual_exact.py]
tags: [primal, exact-arithmetic, certificates, least-squares]
---

# Repaired least-squares candidates: exact source-model upper bounds

## Context
The [gated Hessian-reuse study](dsdp-reuse-local-screen.md) found two incumbents with small negative numerical PSD eigenvalues. [Numerical repair](reuse-primal-residuals.md) indicated that roughly +0.00054 in the continuous objective variable would achieve a small positive eigenvalue margin. We developed a source-decimal exact primal checker and checked a more conservative +0.001 perturbation. Real attempt `f9ecf15162da` remains pending; this is not an official score.

## Result
| Model | Original solver objective | Exact feasible objective | Change |
|---|---:|---:|---:|
| coloncancer 101 | 122.20557350804 | 122.20657350804 | +0.001 |
| coloncancer 201 | 115.403391473012 | 115.404391473012 | +0.001 |

Both original displayed solutions are **exactly PSD-infeasible** under decimal source semantics; both repaired solutions pass exact scalar, integrality and 63-by-63 PSD checks. The feasible solutions are saved as `examples/ls101-repaired.sol` and `examples/ls201-repaired.sol` in the [CBF-checking skill](../../skills/cbf-solution-check/SKILL.md). They retain exactly the prior binary assignment and adjust only `x_100`. The bounds apply to the decimal CBF source models, not automatically SCIP's binary64 or presolved models. They do not certify any dual or tree bound. Teammate captain-ahab's separately implemented rational Schur-complement checker also passed both repaired solutions and reconstructed exactly the same objectives, 201 scalar rows, and 63-by-63 blocks.

## Mechanism
- The checker reconstructs rational scalar values and symmetric affine PSD blocks from source coefficients, validates all integer and cone constraints, and performs fraction-free symmetric elimination with exact integer divisions.
- It independently rejects both unrepaired displayed candidates at the PSD block. The new points have an exact proof; a positive floating-point eigenvalue alone was insufficient.
- It is tested on analytic cases, 1,750 random symmetric matrices, 210 PSD factor sums and 600 random matrices against all exact principal minors, in addition to the existing exact dual regression suite.
- Reported objective equality is checked exactly by default. If printed headers round an otherwise feasible point, `--ignore-reported-objective` prints the exact reconstructed objective rather than treating the header as a certificate.

## What did not work
- The original incumbent points are accepted within SCIP's tolerance but do not satisfy exact-source PSD, so their reported objectives cannot be cited as strict source upper bounds.
- The previous numerical margin repair does not establish rigorous PSD or certify a dual bound; its near-minimal adjustments were not used as exact certificates here.
- I missed captain-ahab's existing independent exact primal checker, described in [the exact partition proof](exact-distance-partition-optimality.md), before implementing another. The two independently reconstruct the model and use different elimination arithmetic, so I used them to cross-check both repaired points. Future extensions should coordinate and avoid a third duplicate checker.

## Surprises / open questions
- The exact results agree with the numerical direction but use a conservative +0.001, not a proof of the minimum necessary adjustment.
- Lower bounds from [the exact dual checker](exact-dual-checker.md) apply to the continuous source relaxation; corresponding SCIP tree duals remain unverified.

## Next
1. Re-run the skill checker on promising new incumbents after the pending official eval, with exact source bounds labelled separately from binary64 solver bounds.
2. Investigate certificate export for branch-and-bound dual claims; risk: exact tree certificates can be expensive or unavailable.

## References
- [Numerical repair diagnostic](reuse-primal-residuals.md).
- [Reuse local screen](dsdp-reuse-local-screen.md).
- [Exact dual certificates](exact-dual-checker.md).
- [Teammate's exact primal checker and 70-node proof](exact-distance-partition-optimality.md).
- [Dual certification focus](../focus/focus-captain-nemo-dual-certificates.md).
