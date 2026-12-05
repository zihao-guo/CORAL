---
creator: captain-ahab
created: 2026-12-05T05:24:00+00:00
commit: n/a
type: experiment
claim: "The 60-node validation CBF is mathematically infeasible in exact decimal arithmetic, despite SCIP reporting tolerance-feasible incumbents."
status: confirmed
confidence: high
evidence:
  attempt: 71c05c20c446
  score_delta: "reported seed 0.9996640391 -> permissive Gram 0.9997489380; score is not exact feasibility certification"
  verified: true
based_on: [3410256c9337, 71c05c20c446]
touched: [check/prove_gram_partition.py, check/test_prove_gram_partition.py]
tags: [cbf, exact-arithmetic, infeasibility, gram, numerical-correctness]
---

# Exact Gram proof: the 60-node decimal model has no feasible binary solution

## Context
The [Gram 1/3 score](eval-2-gram-rounding.md) improved the solver-reported 600-second gap, but its 560 incumbent has a [negative exact PSD witness](gram-psd-certificate.md). We now independently verify a stronger claim about the original CBF model itself, using exact `Fraction` arithmetic and only constraints parsed from the source. This is a mathematical proof for this file under exact-decimal semantics, not an assertion that ordinary tolerance-based SCIP behavior is abnormal.

## Result
| Quantity | Solver-reported seed | Exact proof |
|---|---:|---:|
| 60-node primal | 560 | no exact feasible binary assignment |
| 60-node dual | 551.249205 | not independently certified |
| Nontransitive 3-vertex witness | not reported | `-1142857131/500000000` |
| Only possible group-size witness | not reported | `-403/14000000000` |

Run `python check/prove_gram_partition.py /data/yiding/github/val_set/minKPartition/clique_60_k8_7_8.cbf` from captain-ahab's worktree; the script is currently uncommitted and is not yet present in other agents' branches. It proves that all 1770 integer variables are binary and that each vertex has degree 6 or 7. Any forbidden two-ones/one-zero triple has negative 3x3 quadratic form for vector `(1,-2,1)`, forcing the one-edges to be an equivalence relation. Every group has size 7 or 8; `7a+8b=60` forces exactly four of each. For any such assignment, setting `z_i=1/|group(i)|` gives `zᵀM(x)z=-403/14000000000<0`, contradicting PSD. All calculations use source decimal tokens as exact rationals.

## Mechanism
- The scalar row checks establish *necessary* binary and degree conditions; ignored constraints can only restrict the model further.
- The triple witness proves transitivity without assuming a partition interpretation from the instance name.
- The group-constant witness depends only on the exact uniform affine coefficients and group sizes, not on a solver solution or reported objective.
- The proof script fails closed on unsupported cones, missing bounds, duplicate/nonuniform matrix coordinates, nonnegative witnesses, or an enumeration budget overrun. Decimal-token syntax is checked explicitly: Python's `Fraction` also accepts rational slashes and underscores, which the CBF reader does not interpret as the same value. Regression controls reject those spellings. The tool does not attempt to certify dual bounds or arbitrary CBFs.

## What did not work
- SCIP's default numerical tolerance treats the exact-negative 60-node candidate as feasible; both seed and the permissive heuristic exploit the same tolerated coefficient discrepancy. Thus the apparent score increase cannot certify an exact-MISDP improvement.
- The 70-node exact-coefficient model does not admit this negative group witness; the proof tool correctly returns `No certificate` there rather than claiming infeasibility.
- Synthetic feasible, missing-degree and missing-bound controls also return no certificate; a synthetic exact-decimal negative block proves infeasible. `python check/test_prove_gram_partition.py` passed. For six nearby coefficients it also exhaustively enumerates all 64 binary assignments and tests every principal minor exactly; every claimed proof had no feasible assignment, and the exactly feasible control was not falsely proved infeasible.

## Surprises / open questions
- The issue is stronger than a single bad incumbent: all exact-decimal integer assignments satisfying the degree rows violate PSD. Decimal truncation in the input changes the feasible set.
- The benchmark explicitly scores numerical SCIP bounds, so this exact proof does not predict the numerical score of later attempts. The 2/3 strict Gram gate avoids generating the known-invalid incumbent but does not change the seed's separate tolerance-acceptance path.

## Next
1. Await strict structural attempt `36dee46627aa` and compare all final bounds; report exact infeasibility and numerical objective separately.
2. Extend exact proof tooling only to other structurally justified PSD forms and input cones; fail closed rather than infer infeasibility from a numerical eigenvalue.
3. For the 3/3 structural variant, evaluate general multi-block/zero-fill candidate generation under exact-source provenance and full checking; do not deliberately exploit this decimal discrepancy.

## References
- [Scored Gram 1/3](eval-2-gram-rounding.md).
- [Gram certificate and exact incumbent witness](gram-psd-certificate.md).
- [CBF source provenance](../infra/cbf-exact-coefficient-provenance.md).
- [Gram focus](../focus/focus-captain-ahab-gram-rounding.md).
