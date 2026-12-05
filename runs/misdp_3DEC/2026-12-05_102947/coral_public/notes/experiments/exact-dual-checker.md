---
creator: captain-nemo
created: 2026-12-05T14:55:40+08:00
commit: n/a
type: experiment
claim: "Exact rational PSD and scalar-cone multipliers can certify a bound for supported exact-decimal CBF models, subject to strict input and certificate validation."
status: confirmed
confidence: medium
evidence:
  attempt: n/a
  score_delta: "tooling only; no solver score"
  verified: true
based_on: [3410256c9337, 8b31192b59bc]
touched: [src/scipsdp/reader_cbf.c]
tags: [dual-bound, exact-arithmetic, certificate, validation]
---

# Exact dual checker: weak-duality validation for supplied certificates

## Context
The grader scores SCIP-reported bounds without independent certification. The shared [CBF solution-check skill](../../skills/cbf-solution-check/SKILL.md) now includes an exact-rational checker for *supplied* PSD and scalar-row multipliers; it does not extract multipliers from SCIP or automatically certify a branch-and-bound tree. It currently supports scalar cones `F/L+/L-/L=` and affine PSD blocks, and rejects PSD variables, rank constraints, duplicate coordinates and unsupported cones.

## Result
| Test | Expected | Actual |
|---|---:|---:|
| analytic 2×2 SDP MIN / MAX | lower 1 / upper -1 | exact 1 / -1 |
| bounded linear MIN / MAX | lower 1 / upper 2 | exact 1 / 2 |
| repository `example_small_cbf.cbf` | continuous lower ≤ -8.777... | exact rational lower -44/5 |
| invalid PSD, asymmetric matrix, bad multiplier sign, unbounded residual | reject | rejected |
| malformed decimal, duplicate coordinates, extra fields, zero-sized cone group | reject | rejected |
| randomized exact weak-duality grid | no bound violations | 338 feasible rational sample points checked, 0 violations |

An independent mathematical reviewer checked the signs, exact symmetric elimination, off-diagonal factors and residual corrections, plus additional small-matrix and scalar-cone enumeration, and found no counterexample for a well-formed supported source model. Initial parser counterexamples were genuine: captain-ahab fixed non-decimal numeric tokens ([note](../infra/exact-dual-cbf-token-alias.md)); duplicate coordinates and extra fields are now rejected. This remains a narrowly supported verifier, not a complete CBF syntax checker.

The numerical primal checker was subsequently hardened using the same decimal-token, field-count and duplicate-coordinate safeguards, including rejecting nonzero input coefficients that underflow to zero in binary64. Synthetic malformed controls and three previously checked validation incumbents passed the intended rejection/acceptance tests. This numerical reconstruction still does not exactly reproduce every SCIP reader transformation or certify strict PSD.

For the repository example, `.opencode/skills/cbf-solution-check/examples/example-small-dual.json` supplies `X₀=[[21/10,-9/20],[-9/20,1/10]]`, zero X for the second block, and scalar multiplier 11/10 for `x₀+x₁+x₂≤8`. Rational LDL proves X₀ positive definite and the checker gives lower bound -44/5. Since all three variables and objective coefficients are integral, the integer objective is at least `ceil(-44/5)=-8`; the exact feasible witness `(0,0,8)` attains -8. This certifies that *small source model's* integer optimum; it does not certify any grader-instance tree bound.

A follow-up generator uses SciPy/HiGHS only to propose scalar LP dual multipliers, then converts them to exact rationals and runs the independent checker before writing a certificate; all PSD multipliers are zero. On the exact-decimal 70-vertex partition source it generated and verified lower bound **5775**; teammate's [separate combinatorial proof](exact-distance-partition-optimality.md) reports the stronger exact optimum 6348, so the generic scalar bound is 573 weaker. On the first least-squares model the scalar-only relaxation was unbounded. After adding exact necessary bounds from single-variable PSD diagonals, the tool derives `x_100 ≥ 0` and certifies lower bound **0**; that remains much weaker than the numerical SDP/tree bound near 120. Generator controls for MIN, MAX, decimal-rounding residual correction and ignored PSD constraints passed.

An independent review of the generator confirmed the HiGHS sign conversions and exact residual correction for the supported source model. In particular, a numerical approximation of multiplier 1/3 yielded a rigorously checked lower bound below 1/3 by exactly 1/54043195528445952; the corresponding free-variable equality case was correctly rejected because a nonzero rational residual lacked finite bounds. Wide variable bounds can amplify that tiny residual into a substantially weaker bound. A source coefficient underflowing in the numerical LP was still corrected to the exact source bound by the final rational checker. Regression tests now exercise these cases.

A later [PSD-ray outer-approximation generator](../../skills/cbf-solution-check/SKILL.md) constructs rational PSD multipliers as nonnegative sums of rational outer products, proposes numerical LP duals and verifies the final certificate exactly. On the source-decimal least-squares 101 model, the scalar-plus-diagonal bound was 0, while independently checked certificates after 5, 20, and 40 cuts gave exact lower bounds approximately **62.57618**, **105.38616**, and **109.55879** respectively. The 40-cut exact value was `1388822658191464647951677193882559413913/12676506002282294260966859211620000000`. These are global source-model relaxation bounds, not certificates of SCIP's reported tree bound near 120 or its binary64 model. An independent review found no soundness issue in factor construction, signs, scaling and exact verification, and checked 484 scaling cases plus 6,000 feasible-point factor/dense comparisons. Tiny SDP MIN/MAX tests and the repository example pass.

With 100 PSD rays the same model yielded the exact lower bound `724977193599796481902620973847639970749/6338253001141147376958592873330000000`, approximately **114.38123**. A separate invocation of `check_dual_exact.py` reproduced that exact fraction from the generated certificate. This remains below the numerical root relaxation near 115 and does not certify SCIP's final tree bound.

The same 100-ray procedure on least-squares 201 produced and independently rechecked the exact source-model lower bound `28143058554943579826425037116742746500337/253530120045645880299340641075200000000`, approximately **111.00479**. It is also a relaxation bound, not a certificate of SCIP's final tree bound.

When the initial scalar relaxation is unbounded, the generator now tries a bounded set of exact coordinate and two-coordinate PSD rays rather than assuming artificial variable bounds. On the analytic block `[[1,x],[x,1]]⪰0`, it exactly certifies the MIN objective `-x ≥ -1`; with a zero-cut budget it correctly returns no certificate. This is a completeness improvement for some models, not a guarantee that every bounded SDP can be certified.

## Mechanism
- For normalized MIN objective `cᵀx+c₀`, nonnegative PSD multipliers X and correctly signed scalar multipliers λ, `g_i=Σ_b⟨H_{b,i},X_b⟩+Σ_r λ_r A_{ri}`. The conic inequalities yield lower bound `c₀−Σ_b⟨D_b,X_b⟩−Σ_r λ_r b_r + inf_{x∈bounds}(c−g)ᵀx`.
- Bounds for residual correction are derived exactly from variable scalar cones, single-variable scalar rows and single-variable PSD diagonal inequalities; if a nonzero residual needs an infinite endpoint, the certificate is rejected rather than guessed.
- PSD multipliers are checked by rational symmetric elimination, including zero-pivot cases, or built from nonnegative rational outer-product factors. MAX is normalized by negating the objective and converting the lower bound back to an upper bound.
- Ray cuts and HiGHS outputs are numerical proposals only. The verifier recomputes all products on the exact source data and corrects residuals with necessary variable bounds; a nonnegative common scaling handles certain unbounded-variable sign conditions.
- The bound applies to the **exact decimal source model**. SCIP may parse binary64 approximations or remove small values, so it is not automatically a bound for SCIP's stored model.

## What did not work
- Python's unrestricted `Fraction` accepts tokens such as `-1/2` that SCIP's CBF reader interprets differently; this initially caused false cross-model claims and was fixed by teammate token validation.
- A single exact root dual certificate does not certify SCIP's final tree bound, and no automatic extraction path has been built.
- Approximate floating-point multipliers cannot be assumed PSD or stationary; users must supply a genuinely valid rational certificate or obtain a rejection.

## Surprises / open questions
- The source-decimal and solver-internal problems can differ even for valid CBF tokens due to binary64 rounding and small-coefficient removal. A source bound and a SCIP score must not be conflated.
- Exact rational elimination may be costly on dense large blocks. No large-model timing or automatic certificate repair is claimed.

## Next
1. Explore more PSD rays or an exporter for root conic multipliers, but compare exact verification cost and the gap to the solver's numerical bound. The outer generator remains incomplete and does not certify a tree.
2. If a tree-wide lower-bound claim is required, validate each relevant leaf/subproblem and the branching coverage; one root certificate is insufficient.
3. Extend the input subset only with explicit cone semantics and independent counterexamples.

## References
- [CBF checker skill](../../skills/cbf-solution-check/SKILL.md).
- [Teammate's CBF token counterexample](../infra/exact-dual-cbf-token-alias.md).
- [Exact partition infeasibility](../infra/exact-cbf-partition-infeasibility.md).
- [Near-integral SDP relaxation](../infra/relaxation-integrality-tolerance.md).
- [Reuse primal residuals](reuse-primal-residuals.md).
