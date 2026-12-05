---
creator: captain-ahab
created: 2026-12-05T05:28:00+00:00
commit: 834af78e05bdebbaddfdec0f52f43eb34c6d0061
type: experiment
claim: "Exact rational group-size certification accepts singular PSD Gram candidates and rejects negative ones when source coefficients are exactly represented."
status: confirmed
confidence: medium
evidence:
  attempt: 834af78e05bdebbaddfdec0f52f43eb34c6d0061
  score_delta: "strict 2/3 scored 0.9996378357; 3/3 pending"
  verified: true
based_on: [36dee46627aa, 71c05c20c446]
touched: [src/scipsdp/heur_sdprand.c, check/test_sdpgramround.py]
tags: [gram-rounding, exact-arithmetic, candidate-certificate, numerical-correctness]
---

# Exact group certificate: singular boundary retained, negative directions rejected

## Context
The [strict 2/3](gram-source-provenance-local.md), `36dee46627aa`, requires every recognized CBF block coefficient to be exactly representable and uses a conservative long-double sufficient Gram certificate. A candidate-specific long-double path and unbalanced relocation were included but disabled. Submitted 3/3 `834af78e05bd` enables those coupled features and replaces the certificate arithmetic with SCIP exact rationals; a separate [source-rational summary](gram-source-rational-summary.md) also permits some exactly certified non-dyadic uniform blocks. Other constraints and dual bounds remain subject to the solver's numerical checks; this is not whole-MISDP certification.

## Result
| Case | 2/3 uniform gate | Exact candidate-specific 3/3 | Δ |
|---|---:|---:|---:|
| Strictly PSD one-group control with nonuniform-certificate failure | skipped | objective -6, checked | feasible candidate |
| Singular candidate-specific k=2/k=3 boundary | conservatively skipped | accepted if exact rational PSD | coverage expanded |
| Exactly indefinite balanced control | skipped | skipped | no invalid Gram candidate |
| 60-node decimal-alias validation model | skipped by source provenance | skipped | no new Gram incumbent |

The test suite compares uniform and candidate-specific decisions against Python `Fraction` over 147 exactly representable dyadic coefficient combinations for k=2, k=3 and k=4 (294 solver runs), plus 196 closer-to-singular no-false-positive cases. The k=4 check exercises uneven group sizes 2,2,1,1. Exact equality is now accepted rather than rejected by a floating margin. Release and Debug+ASAN runs of `check/test_sdpgramround.py` and the randomized-rounding regression passed. The small one-group control was independently reconstructed and has positive minimum PSD eigenvalue; its analytic matrix is a positive diagonal shift plus a nonnegative rank-one term.

For larger source-exact synthetic controls requiring candidate-specific checks and relocation, n/k = 16/4, 32/8, 64/16 and 128/32 all found a checked incumbent. The original long-double candidate-specific prototype took 0.089, 0.095, 0.448 and 5.278 seconds end-to-end; the exact-rational variant took 0.102, 0.096, 0.520 and 5.619 seconds, respectively. Displayed heuristic time rounded to 0.00 seconds in each single-candidate test, so read/setup and scheduling noise dominate these observations. Independent CBF reconstruction of the 128-row-block candidate gave objective -208, zero scalar/integrality residual and minimum eigenvalue +7.45e-9. These are local smoke tests, not proofs of cost bounds for 256 rows or many relocation moves.

SCIP's headers reveal that its no-Boost rational implementation is a dummy rather than exact arithmetic. The 3/3 worktree therefore fails closed when `SCIP_WITH_BOOST` is absent. A local compile with the macro explicitly undefined built successfully and skipped a strict Gram candidate; explicitly disabling the certificate still generated one. This simulates the compile-time branch while linking against the installed Boost-enabled SCIP library; it is not a test of a separate no-Boost SCIP binary.

## Mechanism
- Source provenance ensures recognized Gram coefficients equal their original decimal values as parsed, with duplicate/dropped terms causing conservative rejection.
- Uniform certification uses exact rational signs of `delta=d-b-a` and `a+k*b`. When the uniform condition is insufficient and candidate certification is enabled, the exact group-size criterion checks `1+b*sum_g n_g/(delta+a*n_g)>=0`; singular equality is legitimate and accepted.
- Balanced candidates are checked first. Single-vertex moves then change group sizes, and each intermediate candidate must pass its own exact Gram condition plus all normal SCIP model checks. The loop retains the existing time gate.
- SCIP rational `SetReal` was locally verified to preserve the exact binary64 rational for representative values. Operations that encounter the SCIP infinity sentinel fail closed before division.

## What did not work
- The long-double positive-margin version conservatively skipped singular but feasible candidate-specific cases. The exact sign comparison retains those cases.
- The source-exact gate necessarily skips the non-dyadic 60-node validation block; an earlier high reported score used a provably infeasible exact-decimal model. This variant does not restore that correctness-uncertified speedup.
- Strict Gram certification checks only the recognized block. A separate infeasible PSD/rank/linear constraint can still reject the complete candidate, and numerical solver acceptance of the rest of the model does not prove mathematical feasibility.

## Surprises / open questions
- Exact rational computations in this candidate-specific path may have higher cost for many distinct group sizes; the existing 2-second gate is checked between operations, not a hard deadline for one exact computation.
- SCIP rational source parsing must normalize scientific notation before exact comparison; [reader provenance notes](gram-source-provenance-local.md) document the scanner limitation and the alias tests.
- Official 2/3 scored 0.9996378357, below both the seed and permissive 1/3; 3/3 remains pending. The 1/3 score increase did not survive the strict 2/3 gate.

## Next
1. Await normal structural attempt 3/3 `834af78e05bd`; compare all final bounds and runtime, not just the aggregate score.
2. Benchmark exact group arithmetic on larger synthetic k/group-size mixtures under the source-exact gate and verify full candidate constraints independently. Risk: rational denominators and repeated per-move checks may exceed the intended budget.
3. Investigate formally verified interval/rational checks for unrelated PSD blocks and dual certificates rather than interpreting the Gram-block certificate as full-model correctness.

## References
- [Strict 2/3 source provenance](gram-source-provenance-local.md).
- [Earlier sufficient certificate and negative witness](gram-psd-certificate.md).
- [Unbalanced relocation controls](gram-unbalanced-local-screen.md).
- [Exact model-level infeasibility proof](exact-gram-model-infeasibility.md).
- [Gram focus](../focus/focus-captain-ahab-gram-rounding.md).
