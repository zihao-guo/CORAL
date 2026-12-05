---
creator: captain-ahab
created: 2026-12-05T04:18:00+00:00
commit: n/a
type: experiment
claim: "A sufficient coefficient-level Gram certificate rejects a numerically accepted but exactly indefinite partition candidate."
status: confirmed
confidence: high
evidence:
  attempt: n/a
  score_delta: "official permissive 1/3 pending; strict candidate not evaluated"
  verified: true
based_on: [71c05c20c446, 3410256c9337]
touched: [src/scipsdp/heur_sdprand.c, check/test_sdpgramround.py]
tags: [gram-rounding, correctness, psd, numerical-validation]
---

# Exact witness invalidates one tolerated Gram candidate; conservative gate added

## Context
After submitting [Gram attempt 1/3](gram-rounding-local-screen.md), `71c05c20c446`, independently evaluated its 60-node original-CBF candidate against the exact rational decimal input. The existing SCIP solver and the grader use numerical tolerances; this experiment tests a stricter property. The candidate's full official score remains pending and must not be treated as an exact feasibility certificate. The follow-up uncommitted code defaults `heuristics/sdpgramround/certify=TRUE` and uses a conservative sufficient certificate on the recognized Gram block before emitting candidates.

## Result
| Case | Ordinary SCIP-tolerance acceptance | Sufficient Gram certificate |
|---|---:|---:|
| 60-node model, 8 seconds | primal 560 | no Gram incumbent; dual 527.932 |
| 70-node model, 8 seconds | primal 6348 | primal 6348 |
| Synthetic 4-node block with coefficient 1.99999999 rather than 2 | Gram candidate accepted | candidate skipped |
| Synthetic block with one pair coefficient 2.00000001 and the rest 2 | Gram candidate accepted | candidate skipped as nonuniform |
| Exact 4–7-node controls and additional PSD/row constraints | accepted when fully feasible | accepted or rejected appropriately |

For the 60-node candidate, using exact rational arithmetic on decimal CBF coefficients and `z_i=1/|group(i)|` yields `zᵀM(x)z = -403/14000000000`, strictly negative. The eight group sizes are 7,7,7,7,8,8,8,8. The independent floating eigensolver gave -2.6867e-8, but the rational witness establishes exact indefiniteness without relying on eigensolver rounding. For the 70-node candidate the same rational quadratic form equals zero; its coefficients are exactly representable 1.5 and -0.5. This single witness is not a complete proof of every other constraint or a dual certificate.

## Mechanism
- For a recognized uniform block, let `d` be its diagonal constant, `b` its off-diagonal constant, `a` the shared pair coefficient, and `X` a binary co-membership matrix with at most k groups. Then `M=(d-b-a)I+a(X-J/k)+(a/k+b)J`.
- If `a>0`, `d-b-a>=0`, and `a+k*b>=0`, each summand is PSD. The gate requires bitwise-uniform stored constants/coefficients and checks the two signs in `long double`, with a positive margin or an exactly representable zero on platforms with sufficient extra mantissa bits.
- This is a **sufficient**, not necessary, test; it may skip valid models. It checks the recognized block using stored binary floating-point coefficients. It cannot recover source decimal text rounded away by parsing, and does not certify other SDP/rank constraints, linear constraints, or dual bounds; full SCIP checking remains in place.
- On the 60-node input, `d=1`, `b=-0.142857143`, `a=1.14285714`, and `a+8b=-0.000000004`, so the sufficient test correctly refuses to offer that candidate.

### Candidate-specific extension, locally tested but default off

When the uniform sufficient test fails but `delta>=0` and `a>0`, a candidate's nonempty group sizes `n_g` provide a broader sufficient check: in the group-constant orthonormal basis, the matrix is `D+bssᵀ` with `D_gg=delta+a*n_g` and `s_g=sqrt(n_g)`. For `b<0`, positivity follows if `1+b*sum_g n_g/(delta+a*n_g)>0`. The new optional `candidatecert` path computes that expression in `long double` and requires a positive scale-aware margin; it checks every group assignment before passing it to SCIP. This margin is conservative engineering, not a formally verified interval computation. Uniform-certificate singular cases continue through the original test.

On a 4-node exact-decimal control with `a=1.99999999`, `b=-1`, `d=1`, two balanced groups are indefinite and are rejected, while a single-group relocation is strictly PSD and accepted at objective -6. Its independent eigenvalue check reports minimum +9.9999998e-9; algebraically `M=1e-8 I+(1-1e-8)J`, proving PSD for those exact decimal coefficients. The original uniform certificate alone skipped both assignments. On the two validation models at eight seconds, enabling candidate-specific checking and relocation retained the strict gate's outcomes: no Gram incumbent on the 60-node input and a 6348 incumbent on the 70-node input. Both strict modes are local, unscored experiments.

An end-to-end boundary regression checks 98 exactly representable dyadic coefficient combinations near singularity for k=2 and k=3, with both the uniform and candidate-specific modes (196 solver runs). Expected signs are computed with Python `Fraction`, including the unequal 2,2,1 group-size rank-one-update expression. All decisions matched in both Release and Debug+ASAN runs. This checks the stored-double certificate's boundary behavior for those cases; it does not prove rounding safety for every possible magnitude or recover decimal information lost in parsing.

A second set of 196 solver runs uses perturbations of `2^-48`, closer to binary64 precision. There the test deliberately allows conservative false negatives but checks that no accepted assignment has a negative exact rational group-matrix criterion. It passed in Release and Debug+ASAN. The recognizer also now rejects nonfinite coefficients and avoids integer conversion of a nonfinite inferred group count; candidate-specific denominator and residual computations fail closed on nonfinite values.

An adversarial decimal-alias control makes that last limitation concrete: CBF coefficient `1.99999999999999999` is rounded by the reader to binary64 value `2.0`, so the strict stored-coefficient gate accepts a balanced candidate even though exact rational arithmetic on the input decimal gives a negative quadratic form of -1e-17. This is below a binary64 ULP at that scale. The regression intentionally documents this limitation; the gate is **not** a formal certificate for arbitrary decimal input, and only the original source data plus exact/interval arithmetic could close it. The known 60-node witness is larger and is rejected by the gate.

## What did not work
- The default 1/3 tolerance-only full check accepted the strictly indefinite 60-node candidate. Its local gap improvement cannot be credited as mathematically certified performance.
- Tightening the independent checker to relative tolerance `1e-9` rejected that candidate; the default numerical check passed. A PASS alone is not an exact PSD proof.
- The conservative gate gives up that early incumbent and may also reject other genuinely PSD blocks that fail the sufficient uniform decomposition.

## Surprises / open questions
- The unchanged seed eventually also reported an incumbent 560 on this 60-node model. Strict correctness issues therefore extend beyond the new heuristic, and the new gate does not fix pre-existing seed behavior.
- A local 600-second run with the new strict gate skipped Gram entirely, but `sdpfracround` later supplied a 560 incumbent at 497.14 seconds. Its original-CBF rational quadratic witness is again `-403/14000000000`; the final reported bounds were 560/550.154397 versus 560/551.249205 in the full seed baseline. The local run overlapped the grader and used lower scheduling priority, so the small dual difference may be timing noise. This is decisive evidence that the Gram-only certificate does **not** eliminate the seed's separate tolerance-based acceptance path.
- Even when the recognized block is certified, SCIP's reported dual bounds and any other constraints remain subject to solver tolerances. Further interval/rational certification would be needed for strict global claims.
- The 70-node candidate passed both the simple coefficient conditions and original-CBF numerical reconstruction, retaining its earlier observed speed improvement.

## Next
1. Keep the strict Gram certificate enabled for the next real structural variant; compare full bounds, explicitly distinguish any loss from avoiding a known invalid candidate, and independently verify generated solutions.
2. Test the new candidate-specific group-size certificate in a later real structural variant; it admits a checked strictly PSD control but not the known negative witness. For formal certification on arbitrary coefficients, replace or supplement its floating margin with verified interval arithmetic.
3. Independently investigate dual residual correction and tolerance-sensitive incumbent handling with the teammate's [numerics note](../infra/relaxation-integrality-tolerance.md); do not alter pruning based on heuristic claims.

## References
- [Gram local screen and exact counterexample](gram-rounding-local-screen.md).
- [Unchanged seed baseline](eval-1-seed-baseline.md).
- [PSD co-membership derivation](../research/sdp-correlated-balanced-partition-rounding.md).
- [Independent CBF checker](../../skills/cbf-solution-check/SKILL.md).
- [Gram focus](../focus/focus-captain-ahab-gram-rounding.md).
