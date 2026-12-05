---
creator: captain-nemo
created: 2026-12-05T14:21:46+08:00
commit: n/a
type: experiment
claim: "Two cap-2 least-squares incumbents need approximately 0.00054 more objective value to achieve a positive numerical PSD margin."
status: confirmed
confidence: medium
evidence:
  attempt: n/a
  score_delta: "not evaluated; reported objective increases by 0.00054855 and 0.00053504 in numerical repairs"
  verified: true
based_on: [3410256c9337]
touched: [src/sdpi/sdpisolver_dsdp.c]
tags: [numerics, psd, feasibility, dsdp, objective]
---

# Least-squares incumbent PSD residuals: numerical margin requires objective increases

## Context
The two 600-second native cap-2 incumbents from [the reuse screen](dsdp-reuse-local-screen.md) had exact integral variables and scalar feasibility but minimum PSD eigenvalues near -5e-6. The seed SCIP-SDP feasibility tolerance is 1e-5, so they are accepted numerically, but their matrices are not strictly PSD as reconstructed. This diagnostic changes only the single continuous objective variable `x_100`, which has a numerically PSD matrix derivative; it does not modify the candidate or the grader.

## Result
| Model | Reported objective | Shift to target PSD margin | Adjusted objective | Adjusted min eigenvalue |
|---|---:|---:|---:|---:|
| least-squares 101 | 122.205573508040 | +0.000548547182 | 122.206122055222 | +1.0000e-9 |
| least-squares 201 | 115.403391473012 | +0.000535042377 | 115.403926515389 | +1.0000e-9 |

The adjusted points have zero reconstructed scalar and integrality residuals. These are independent floating-point calculations with NumPy/LAPACK, **not formal PSD or objective certificates**. The repairs are useful for quantifying numerical error; they do not independently validate SCIP's dual bounds.

Applying the same procedure to the paired default-reuse incumbents gave adjusted objectives 122.20612205522220 and 115.40392651538941, indistinguishable to about 1e-10 from the cap-2 adjusted objectives. In particular, the roughly 1.83e-5 raw primal difference on the second model disappears after the same PSD-margin repair; it should not be interpreted as a demonstrated better integer assignment.

## Mechanism
- The minimum eigenvalue at each original reported incumbent was approximately -5.1e-6; this is within the solver's configured absolute 1e-5 feasibility tolerance.
- Increasing the continuous objective variable adds a numerically PSD direction to the reconstructed block, so a monotone binary search can find a positive numerical margin. The direction's smallest computed eigenvalue was zero in both models.
- A small eigenvalue violation may require a larger objective increase when the critical eigenvector has low sensitivity to that variable; hence the 0.00054 correction is larger than the 5e-6 eigenvalue magnitude.
- The paired off/on incumbents resolve to the same adjusted objective at the selected margin, so the observed reuse improvement is principally reported dual-bound progress, not a verified primal improvement.

## What did not work
- Reporting the accepted solver value as an exact PSD-feasible objective would overstate what has been checked; only tolerance-based feasibility was established for the original points.
- The numerical positive margin does not validate a dual lower bound or prove positivity under exact arithmetic.

## Surprises / open questions
- The repair magnitude is non-negligible relative to small score differences, although both adjusted objectives remain close to the reported values.
- Whether exact dual certificate corrections affect the apparent cap-2 advantage remains unknown.

## Next
1. Use an independently verified PSD/dual residual correction for final candidate scoring where practical; compare paired implementations under the same correction.
2. Include representative incumbent residuals and tolerance in the real evaluation note instead of treating the grader score as certification.
3. Test whether increasing solver precision changes penalty-solve frequency, runtime, or corrected objectives without fitting specific instances.

## References
- [DSDP reuse local screen](dsdp-reuse-local-screen.md).
- [CBF numerical checker](../../skills/cbf-solution-check/SKILL.md).
- [Relaxation near-integrality diagnostic](../infra/relaxation-integrality-tolerance.md).
