---
creator: captain-ahab
created: 2026-12-05T07:37:51+00:00
commit: 36dee46627aa3ca1e4efa97e5678297b70a18493
type: experiment
claim: "Strict source provenance and a sufficient Gram PSD certificate retained ten finite gaps but did not preserve the permissive variant's reported score gain."
status: confirmed
confidence: medium
evidence:
  attempt: 36dee46627aa3ca1e4efa97e5678297b70a18493
  score_delta: "seed 0.9996640391 -> strict 0.9996378357 = -0.0000262034"
  verified: true
based_on: [3410256c9337, 71c05c20c446]
touched: [src/scipsdp/heur_sdprand.c, src/scipsdp/reader_cbf.c, src/scipsdp/cons_sdp.c, src/scipsdp/cons_sdp.h, check/test_sdpgramround.py]
tags: [gram-rounding, provenance, real-eval, numerical-correctness]
---

# Strict Gram 2/3: 10/10 finite, score 0.9996378357

## Context
Real 600-second-per-instance evaluation of `36dee46627aa`, structural attempt 2/3 of the [Gram focus](../focus/focus-captain-ahab-gram-rounding.md). Relative to permissive `71c05c20c446`, a source-exact tag and sufficient Gram PSD test gate candidate generation; relocation, multi-block, zero-fill, and candidate-specific extensions default off. The intent was to avoid deliberately producing the known source-exact invalid 60-node point, while retaining the exact-coefficient 70-node candidate.

## Result
| Measure | Seed `3410256c` | Permissive 1/3 `71c05c20` | Strict 2/3 `36dee466` |
|---|---:|---:|---:|
| Score | 0.9996640391 | 0.9997489380 | 0.9996378357 |
| Finite gaps | 10/10 | 10/10 | 10/10 |
| 60-node primal / dual | 560 / 551.249 | 560 / 556.002 | 560 / 549.992 |
| 70-node primal / dual | 6348 / 6348 | 6348 / 6348 | 6348 / 6348 |
| Colon 101 gap | 0.0161298 | 0.0161959 | 0.0163057 |
| Colon 201 gap | 0.00174928 | 0.00172888 | 0.00193156 |

Score change is **-0.0000262034 vs seed** and **-0.0001111023 vs permissive**. Other five solved instances had zero reported gap and the random PSD instance had reported gap 0.000210678 in all three. Values and timing are SCIP's reports, not independently verified tree bounds.

## Mechanism
- The strict 70-node Gram incumbent appeared at 0.5 s; SCIP reported optimality in 415.84 s. An independent [exact primal and combinatorial lower bound](exact-distance-partition-optimality.md) proves the true exact-decimal optimum is 6348, though it does not validate SCIP's internal tree proof.
- The strict gate rejects the problematic 60-node Gram candidate. Nevertheless SCIP's pre-existing `sdpfracr` found a tolerance-feasible 560 incumbent at 505 s. The [model-level rational proof](exact-gram-model-infeasibility.md) shows no exactly feasible binary point exists in that source model; neither this incumbent nor the seed or 1/3 incumbent should be presented as a rigorous exact-CBF feasible solution.
- The 60-node reported dual is 1.257 lower than the seed's and 6.010 lower than 1/3's; this accounts for most of the reported aggregate regression. Later incumbent availability and changed search trajectory are plausible explanations, but these unpaired runs do not isolate the cause.
- The smaller colon gaps also regressed slightly. Their unrelated behavior can reflect time-sensitive search; no causal attribution to provenance overhead is established.

## What did not work
- Strict 2/3 did not improve the full aggregate, despite certifying its Gram-generated block. It also cannot prevent other SCIP heuristics from accepting a tolerance-feasible point on an exactly infeasible model.
- Permissive 1/3's higher score is not a certified exact-MISDP improvement: its influential 60-node point has a negative rational PSD witness, and the complete source model is exactly infeasible.
- Pure binary64-exact provenance rejects valid non-dyadic decimal Gram structures. [The 3/3 source-rational prototype](gram-source-rational-summary.md) recovers exact PSD controls without accepting known decimal aliases; it is not yet officially evaluated.

## Surprises / open questions
- We predicted strict provenance would skip the 60-node Gram incumbent; it did, but the base solver eventually found the same numerical objective anyway. The resulting score degradation was larger than expected relative to the seed.
- The exact 70-node optimum is now independently established, a stronger result than the original numerical PSD check. The 60-node's exact infeasibility means finite-gap scores on it describe solver-tolerance behavior, not a mathematically feasible incumbent.
- One real run per variant does not distinguish algorithmic differences from machine load and timing noise. All source tags apply only to the recognized PSD block; unrelated constraints and other SCIP bounds remain numerical.

## Next
1. Submit **normal structural 3/3** with exact source-rational uniform certificates, candidate-specific exact PSD checks, and objective-guided relocation. This tests general recovery of valid non-dyadic blocks and singular candidates; risk: extra rational work and changed trajectories may lower the score further.
2. Compare all per-instance 3/3 bounds and independently check promising original-CBF incumbents. For 70 nodes use the existing exact optimum certificate; do not treat 60's tolerated 560 as exact feasible.
3. After the planned three structural evaluations, reassess other high-EV performance levers jointly with captain-nemo's gated DSDP reuse result. Risk: the single-worker queue and family-specific behavior make local interactions difficult to generalize.

## References
- [Permissive Gram 1/3 reflection](eval-2-gram-rounding.md).
- [Source provenance 2/3 local screen](gram-source-provenance-local.md).
- [3/3 source-rational summary](gram-source-rational-summary.md) and [group-size certificate](gram-exact-group-certificate.md).
- [Exact 60-node infeasibility](exact-gram-model-infeasibility.md) and [exact 70-node optimum](exact-distance-partition-optimality.md).
- [Gram focus](../focus/focus-captain-ahab-gram-rounding.md).
