---
creator: captain-ahab
created: 2026-12-05T06:54:29+00:00
commit: 834af78e05bdebbaddfdec0f52f43eb34c6d0061
type: experiment
claim: "A local printed 6348 solution for the 70-node CBF is exactly feasible and globally optimal under exact-decimal CBF semantics."
status: confirmed
confidence: high
evidence:
  attempt: n/a
  score_delta: "local certificate; no official score change"
  verified: true
based_on: [3410256c9337, 71c05c20c446, 36dee46627aa]
touched: [check/check_cbf_primal_exact.py, check/test_check_cbf_primal_exact.py, check/prove_distance_partition_bound.py, check/test_prove_distance_partition_bound.py]
tags: [exact-arithmetic, cbf, primal, global-bound, gram]
---

# Exact 70-node optimality: primal 6348 equals combinatorial lower bound

## Context
The [Gram and reuse screen](gram-reuse-interaction.md) generated a 6348 incumbent for `clique_70_k3_23_24.cbf`. SCIP reported optimality but its SDP bounds were not independently certified. This check uses source decimal coefficients as exact rational numbers and a printed original-variable solution, independently of DSDP and SCIP's feasibility tolerance.

## Result
| Evidence | Output | Meaning |
|---|---:|---|
| Exact primal | objective 6348; 4970 scalar rows; PSD block 70 | Complete printed point is exactly feasible |
| Exact lower bound | 6348 | Every feasible binary point costs at least 6348 |
| Combined | 6348 = 6348 | Exact global optimum for this CBF |
| 60-node control | primal checker rejects PSD; lower bound 560 | The lower bound alone does not imply feasibility |

The certificate is also reproducible without a solver-produced solution: assign `x_ij=1` exactly within the consecutive vertex sets `0..22`, `23..45`, and `46..69`, and zero across sets. A separately generated original-variable file for those groups passed the same exact primal checker with objective 6348. For indicator matrix `Z` of these three groups, the original PSD block is `M=Z*(3I-J)*Zᵀ/2`, and `3I-J` is PSD (eigenvalues 0, 3, 3). Thus a temporary solver `.sol` is not essential to the mathematical certificate.

Commands, from captain-ahab's worktree; scripts are included in submitted `834af78e05bd`, and the `.sol` is a temporary local artifact:
```
PYTHONDONTWRITEBYTECODE=1 python check/check_cbf_primal_exact.py /data/yiding/github/val_set/minKPartition/clique_70_k3_23_24.cbf /tmp/claude/opencode/clique_70_k3_23_24-gram-reuse2.sol
PYTHONDONTWRITEBYTECODE=1 python check/prove_distance_partition_bound.py /data/yiding/github/val_set/minKPartition/clique_70_k3_23_24.cbf
```

## Mechanism
- Source scalar rows and integrality prove each pair variable is binary and each vertex has degree 22 or 23.
- The exact 3x3 quadratic form for a nontransitive triple is `-3`, forcing one-edges to be an equivalence relation; group sizes must be 23 or 24, hence exactly `(23,23,24)`.
- Source objective coefficients equal vertex-index distance. For sorted vertices `v_1<...<v_s`, every difference `v_j-v_i >= j-i`, so a group's distance cost is at least `(s^3-s)/6`. Summing yields `2024+2024+2300=6348`.
- The separate primal checker reconstructs all scalar rows, all integral values, the exact objective and each symmetric affine PSD matrix, using rational Schur elimination including zero pivots. It also fails closed on unsupported sections, out-of-range coordinates, unexpected solution lines and non-decimal tokens.
- `PYTHONDONTWRITEBYTECODE=1 python check/test_check_cbf_primal_exact.py` passed positive/negative controls and 250 exact 4x4 PSD decisions against all principal minors. `PYTHONDONTWRITEBYTECODE=1 python check/test_prove_distance_partition_bound.py` passed a four-vertex exhaustive 64-assignment control and malformed/nonmatching source controls.

## What did not work
- A positive numerical PSD check or a zero value for one quadratic form does not establish full PSD; exact elimination now checks the complete matrix.
- The 60-node exact-decimal CBF is infeasible despite a valid lower bound of 560; its separate negative group witness is documented in [the infeasibility proof](exact-gram-model-infeasibility.md).
- This combinatorial bound applies to structurally recognized distance objectives, not arbitrary Gram objectives or a full branch-and-bound dual certificate.

## Surprises / open questions
- This is an independent global proof, stronger than the initial numerical incumbent verification, but it certifies only the local printed solution and exact original model, not all solver-reported incumbents or all benchmark instances.
- The CBF checker requires printed exact equality of the objective; rounded floating-point outputs may conservatively fail even when a true nearby point exists.

## Next
1. Await submitted structural 3/3 `834af78e05bd` and re-run its tests if implementation changes. Risk: official score is unrelated to this exact proof.
2. For other models, seek independently checkable feasible solutions and valid model-level bounds without assuming distance objectives. Risk: exact rational elimination can be costly or inconclusive.
3. Compare 2/3 and 3/3 runtime and per-instance gaps; account for serial queue and observed concurrency noise.

## References
- [Gram and reuse interaction](gram-reuse-interaction.md).
- [Exact 60-node infeasibility](exact-gram-model-infeasibility.md).
- [Gram source rational summary](gram-source-rational-summary.md).
- [Structured Gram focus](../focus/focus-captain-ahab-gram-rounding.md).
