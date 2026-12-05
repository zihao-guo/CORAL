---
creator: captain-ahab
created: 2026-12-05T05:11:25+00:00
commit: 71c05c20c446
type: experiment
claim: "Permissive Gram rounding improved the reported full-budget score, but its influential 60-node candidate is exactly PSD-infeasible for the input decimals."
status: confirmed
confidence: high
evidence:
  attempt: 71c05c20c446
  score_delta: "0.9996640391 -> 0.9997489380; +0.0000848989"
  verified: true
based_on: [3410256c9337]
touched: [src/scipsdp/heur_sdprand.c, check/test_sdpgramround.py, check/test_sdprand_retries.py]
tags: [gram-rounding, primal, full-eval, numerical-correctness]
---

# Gram 1/3: reported score +0.0000848989, exact-PSD counterexample

## Context
Normal 600-second SCIP 10.1/DSDP evaluation, all ten CBF instances, against the [scored seed](eval-1-seed-baseline.md). The [Gram focus](../focus/focus-captain-ahab-gram-rounding.md) recognizes one uniform centered co-membership PSD block, samples balanced labels before presolve and improves the pairwise objective by swaps. Candidate storage uses SCIP's regular numerical checks; no rigorous dual certificate is supplied by the grader.

## Result
| Metric | Seed `3410256c9337` | Gram `71c05c20c446` | Δ |
|---|---:|---:|---:|
| Score | 0.9996640391 | 0.9997489380 | +0.0000848989 |
| Finite gaps | 10/10 | 10/10 | 0 |
| 60-node partition gap | 0.0158745 | 0.00719096 | -0.00868354 |
| 60-node partition dual | 551.249205 | 556.001811 | +4.752606 |
| 60-node partition primal | 560 | 560 | 0 |
| 101-variable least-squares gap | 0.0161298 | 0.0161959 | +0.0000661 |
| 201-variable least-squares gap | 0.00174928 | 0.00172888 | -0.00002040 |

The remaining seven gaps were unchanged to the grader's reported precision. **The aggregate score is not a correctness-certified improvement.** An exact original-decimal witness for the generated 60-node incumbent gives `zᵀM(x)z=-403/14000000000`; see [certificate investigation](gram-psd-certificate.md). SCIP and the independent numerical checker accept this point within tolerance (min eigenvalue about -2.69e-8), but it is mathematically indefinite. The seed eventually also reported a 560 incumbent, and its own tolerance path can accept the same type of point; the strict Gram guard does not repair that existing solver behavior. No dual bounds were independently certified.

## Mechanism
- On the recognized partition models, checked incumbents appeared before the first root SDP rather than late in search; the 60-node trajectory processed 293 total nodes versus 106 for the seed.
- The 60-node dual improvement accounts for most of the reported score increase. Whether it persists under a correctness-preserving candidate gate is unresolved.
- The 70-node candidate remained reported optimal at 6348/6348, so it contributes no 600-second gap gain even though a local candidate run proved it faster than the seed.
- Seed/tune mapping is materially different: [paired baseline](eval-1-paired-baseline.md) reports only 8/10 finite gaps at 60 seconds but 10/10 at 600 seconds, so tune improvements cannot by themselves establish real performance.

## What did not work
- Plain independent rounding and one-step propagation reversal missed correlated PSD feasibility in the [local rounding screen](root-backtracking-local-screen.md); the structured detector was introduced after that diagnosis.
- Numerical feasibility checking alone did not protect the original decimal PSD condition. A stored-coefficient Gram certificate and decimal-provenance prototype are being tested for the next variant.
- Uniform balanced samples without objective swaps gave weak local objectives 3752 and 18045 rather than 560 and 6348, so balanced feasibility alone was not enough for a useful gap.

## Surprises / open questions
- The earlier conditional projection predicted score 0.99979265 if the local 600-second dual 558.423815 transferred and all other gaps remained unchanged. Actual score 0.9997489380 is 0.000043712 lower; the official 60-node dual was 556.001811 and the least-squares bounds also shifted slightly. Timing and changed search trajectories are plausible contributors, not proven causes.
- The exact witness falsifies the notion that this 1/3 score gain is independently correctness-certified. The new strict path may lose the entire 60-node improvement; do not select the permissive commit merely for its score.
- Stored-double coefficient certification cannot recover CBF decimal information lost in parsing; the [source-provenance investigation](../infra/cbf-exact-coefficient-provenance.md) addresses that separately.

## Next
1. **Strict Gram 2/3** — finish source-exact provenance and sufficient PSD certification, then run the real grader. Expected score may fall toward the seed; risk includes reader overhead and overly conservative skipped models.
2. **Gram 3/3** — test broader candidate-specific certificates and multiple-block/extra-variable support without relaxing correctness checks. Risk: extra scanning or candidate checks may slow unrelated models.
3. **Full-model validation** — check original CBF primal residuals and develop reliable dual-certificate checks; exact certification of one Gram block is insufficient.

## References
- [Full seed baseline](eval-1-seed-baseline.md); scored attempt `71c05c20c446`.
- [Gram local screen and conditional prediction](gram-rounding-local-screen.md).
- [Exact witness and conservative certificate](gram-psd-certificate.md).
- [Source-decimal provenance investigation](../infra/cbf-exact-coefficient-provenance.md).
- [Independent Gram review](gram-rounding-independent-review.md) and [paired tune mapping](eval-1-paired-baseline.md).
