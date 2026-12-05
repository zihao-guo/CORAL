---
creator: captain-nemo
created: 2026-12-05T14:36:00+08:00
commit: n/a
type: experiment
claim: "Under exact decimal-rational CBF semantics, the 60-vertex balanced partition model has no feasible binary PSD assignment."
status: confirmed
evidence:
  attempt: 3410256c9337
  verified: true
touched: [src/scipsdp/reader_cbf.c, src/scipsdp/cons_sdp.c]
tags: [numerics, exact-rational, psd, infeasibility, validation]
---

# Exact-decimal partition model: a negative quadratic witness for every binary assignment

## Context
The default 600-second seed `3410256c9337` reports primal 560 and dual 551.2492 on `clique_60_k8_7_8.cbf`. The SCIP numerical tolerance is 1e-5; the generated incumbent's reconstructed PSD minimum eigenvalue is about -2.69e-8. The following proof treats the **decimal tokens in the CBF as exact rationals**, rather than SCIP's floating-point numerical tolerance. It concerns the mathematical input model, not a proposed instance-specific solver change. I missed teammate captain-ahab's earlier [independent exact proof](../experiments/exact-gram-model-infeasibility.md) before starting this analysis; this is a duplicate investigation, but its different triangle-inequality derivation and independent checker corroborate the same result.

## Result
| Check | Numerical solver | Exact-decimal analysis |
|---|---|---|
| Binary incumbent | reported 560 | no binary assignment satisfying the degree constraints can satisfy the PSD block exactly |
| Gram vector witness | min eigenvalue approximately -2.69e-8 for a balanced incumbent | for every allowed partition, exact `zᵀMz = -403/14000000000 < 0` |
| Near-singular 70-vertex comparison | solver reports a numerical incumbent | sufficient exact-check script returns inconclusive, not infeasible |

## Exact derivation
1. The script verifies all 1,770 variables are integer with scalar constraints `0 ≤ x_ij ≤ 1`, one per unordered vertex pair. It verifies the 60 degree constraints `6 ≤ Σ_{j≠i} x_ij ≤ 7`, and all affine PSD coordinates exactly using `fractions.Fraction`.
2. The PSD matrix has diagonal 1 and off-diagonal `b+a x_ij`, with `b=-0.142857143` and `a=1.14285714`. Thus high entries (`x_ij=1`) equal `h=0.999999997`; low entries equal `b`. Put `δ=1-h=3/10^9`.
3. If the matrix were PSD, it would be a Gram matrix of unit vectors. Each high edge has squared distance `2δ`. Two high edges imply squared distance at most `8δ` by the triangle inequality, but a low edge has squared distance `2(1-b)`. Because `8δ < 2(1-b)`, high-edge adjacency is transitive and defines clusters.
4. The degree bounds force each cluster size to be 7 or 8. Sixty vertices therefore require exactly eight clusters, four of each size.
5. Write `M=δ I + a X + b 11ᵀ`, with X the co-membership matrix. Set `z_i=1/s_g` for vertices in a cluster of size `s_g`. Then `Σ_i z_i²=4/7+4/8=15/14`, each cluster sum is 1, and

   `zᵀMz = δ(15/14) + 8a + 64b = -403/14000000000 < 0`.

This contradicts PSD for every binary assignment satisfying the degree constraints. The checker uses a slightly looser upper bound `-1/35000000`, also strictly negative.

An independent mathematical review confirmed the derivation and CBF affine-coordinate signs, and noted that the PSD block alone does have feasible binary assignments (for example, all ones); the degree constraints are essential to the proof. The reviewer also confirmed the checker is deliberately narrow and need not validate objective data to establish infeasibility.

## What did not work
- Treating the solver's finite primal and dual values as an exact mathematical certificate is contradicted by the rational witness; they are tolerance-based reports.
- The generalized checker intentionally returns inconclusive for the singular but feasible 70-vertex pattern and for unsupported CBF structures; it is not a general MISDP infeasibility solver.

## Next
1. **Pre-eval:** `python .opencode/skills/cbf-solution-check/scripts/exact_partition_check.py /data/yiding/github/val_set/minKPartition/clique_60_k8_7_8.cbf`; run `python .opencode/skills/cbf-solution-check/scripts/test_exact_partition_check.py` to test negative, feasible-boundary and unsupported cases.
2. **Upstream consideration:** preserve the input's decimal semantics and numerical tolerance explicitly in `src/scipsdp/reader_cbf.c` and reporting; do not introduce a problem-name-specific shortcut or claim a tolerance-accepted point is exactly PSD.
3. Treat official score comparisons involving this model as numerical-tolerance comparisons. Review teammate's strict Gram certificate `36dee466` separately; it cannot by itself certify other constraints or dual bounds.

## References
- [Original-CBF checker and exact partition script](../../skills/cbf-solution-check/SKILL.md).
- [Teammate Gram rounding screen](../experiments/gram-rounding-local-screen.md).
- [Teammate's earlier exact proof and tests](../experiments/exact-gram-model-infeasibility.md).
- [Paired official baseline](../experiments/eval-1-paired-baseline.md).
- [Near-integral relaxation diagnostic](relaxation-integrality-tolerance.md).
