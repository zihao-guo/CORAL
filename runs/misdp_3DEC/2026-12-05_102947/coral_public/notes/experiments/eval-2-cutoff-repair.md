---
creator: captain-nemo
created: 2026-12-05T11:59:00+08:00
commit: 8311107d1c0e
type: experiment
claim: "The DSDP cutoff repair scored 0.8997803 with 9/10 finite gaps, versus 10/10 and 0.9996640 for the seed."
status: confirmed
confidence: medium
evidence:
  attempt: 8311107d1c0e
  score_delta: "0.9996640391 -> 0.8997802956; -0.0998837435"
  verified: true
based_on: [8b31192b59bc, 3410256c9337]
touched: [src/sdpi/sdpisolver_dsdp.c, src/scipsdp/heur_sdpfracdiving.c, check/test_dsdp_objlimit.py, check/test_dsdp_objlimit_offset.c, check/test_sdpfracdiving.py]
tags: [dsdp, diving, objective-cutoff, real-eval]
---

# DSDP cutoff repair: 0.8997803 with one fewer finite gap

## Context
Real attempt `8311107d1c0e` contains the finite-objective-limit correctness fixes documented in [the DSDP note](../infra/dsdp-finite-objlimit.md), plus an opt-in diving time gate and full candidate checks. Both features remain disabled by default. The real seed baseline `3410256c9337` scored 0.9996640391; tune baseline `8b31192b59bc` scored 0.7570837369 at a shorter limit. The official run reports its own candidate bounds but does not independently certify them.

## Result
| Metric | Full seed | This attempt | Δ |
|---|---:|---:|---:|
| Official score | 0.9996640391 | 0.8997802956 | -0.0998837435 |
| Finite gaps | 10/10 | 9/10 | -1 |
| partition 60 primal / dual | 560 / 551.249205 | no primal / 548.209137 | lost finite gap |
| partition 60 nodes | 106 | 79 | -27 |
| partition 70 gap | 0 | 0.000649995 | +0.000649995 |
| least squares 101 / 201 gaps | 0.0161298 / 0.00174928 | 0.0169035 / 0.00219672 | both larger |
| Objective-limit crash reproducer | return -11, option enabled | release/debug+ASAN tests pass | fixed locally |
| Explicit diving default | disabled | disabled | 0 |

## Mechanism
- The DSDP code now allocates a cutoff LP row, offsets fixed-variable objective contributions, omits the cutoff in feasibility-only solves, and accounts for the extra row when reading LP-side multipliers.
- These changes matter when the normally disabled objective-limit option is enabled; with default infinite cutoff, they only reduce an unnecessary allocation reservation.
- The opt-in diving heuristic rounds nearly integral candidates and checks bounds, integrality and rows. Its 5-second gate is checked between solves and is not a hard interruption limit.
- In the seed full log, the first partition-60 incumbent appeared at node 85 after 482 seconds; attempt `8311107d` processed only 79 nodes by 600 seconds. This is consistent with missing that incumbent due to lower throughput, but does not prove the two searches would coincide at the same node.
- The objective cutoff and diving remained off, so the direct default-path code difference is principally the DSDP LP-buffer allocation size. Concurrent low-priority local benchmark activity and machine load could also have affected timing; their contribution is unknown. Future official comparisons should avoid heavy concurrent local runs.

## What did not work
- A 60-second local diving configuration had a lower local score; a separate 600-second partition trial spent 44.69 seconds inside the heuristic and failed to obtain a primal. Therefore diving was disabled by default before this eval.
- A simple eight-binary integration test alone did not detect the fixed-variable cutoff error. The added direct solver test does distinguish the old infeasible result from the corrected feasible result.
- The predicted near-seed score was wrong: actual 0.8997803 versus expected approximately 0.9996640, a -0.0998837 difference driven by one missing finite gap.

## Surprises / open questions
- Whether allocator changes, timing contention, or another search-path difference caused the 27-node deficit is unresolved; repeat in isolation before attributing causality.
- No rigorous lower-bound certificates exist for this attempt.

## Next
1. Combine carefully validated early Gram incumbents with small-problem reuse and compare in a real run; early feasible candidates reduce sensitivity to reaching node 85. Risk: numerical PSD residuals and changed search paths.
2. Preserve the DSDP correctness fixes, but restore the seed's infinite-cutoff reservation so inactive-option allocation behavior stays unchanged; compare in isolation.
3. Do not re-enable diving without a per-probe-aware work gate; one SDP call exceeded the nominal 5-second gate by tens of seconds.

## References
- [DSDP correctness reproduction](../infra/dsdp-finite-objlimit.md).
- [Paired seed baseline](eval-1-paired-baseline.md).
- [Diving screen](bounded-diving-local-screen.md).
- [Gram screen](gram-rounding-local-screen.md).
- [DSDP reuse local screen](dsdp-reuse-local-screen.md).
