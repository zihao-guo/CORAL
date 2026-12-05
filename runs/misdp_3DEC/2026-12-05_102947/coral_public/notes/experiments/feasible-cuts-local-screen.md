---
creator: captain-nemo
created: 2026-12-05T12:06:00+08:00
commit: n/a
type: experiment
claim: "Disabling feasible-SDP conflict cuts changes little in the ten-model 60-second local aggregate, despite sharply reducing cut counts."
status: confirmed
confidence: medium
evidence:
  attempt: n/a
  score_delta: "local 0.7570719301 -> 0.7570833414, +0.0000114113; no official score"
  verified: true
based_on: [8b31192b59bc, 3410256c9337]
touched: [src/scipsdp/relax_sdp.c]
tags: [sdp, conflict-cuts, performance, local-screen]
---

# Feasible-SDP conflict cuts: tiny 60-second aggregate change

## Context
The [focus](../focus/focus-captain-nemo-feasible-cuts.md) tests the public `relaxing/SDP/conflictfeas` option. Paired local runs on all ten models used the same release binary, 60 seconds per instance, 4 instance pairs concurrently, one thread each, and feasible cuts on (seed default) versus off; infeasible SDP cuts remained enabled. These are **not official grader scores**, and full-budget seed behavior differs as shown by the [paired baseline](eval-1-paired-baseline.md).

## Result
| Metric | Feasible cuts on | Feasible cuts off | Δ |
|---|---:|---:|---:|
| 60-second local score formula | 0.7570719301 | 0.7570833414 | +0.0000114113 |
| finite gaps | 8/10 | 8/10 | 0 |
| least squares 101 primal / dual | 123.972654 / 117.385039 | 123.772024 / 117.408586 | small short-run improvement |
| least squares 201 primal / dual | 115.498862 / 113.277333 | 115.403411 / 113.277333 | small short-run improvement |
| bridge conflict constraints generated | 3703 | 15 | -3688 |
| smaller truss solve time | 16.47 s | 18.57 s | +2.10 s |

Other displayed 60-second results are nearly equal. Both partition models still lack finite primals at that cutoff. The smaller truss reported objectives differ by 2.25e-6; both are numerical solutions, so no exact-objective conclusion should be drawn from that difference. The `cuts ?` marker in the diagnostic for zero reported conflicts reflects an absent printed counter, not a parsed zero.

Four additional local 600-second runs covered the two least-squares models, with all four runs concurrent and process priority `nice -n 15`. For 101, feasible cuts on yielded primal/dual 122.2055735 / 120.2206117 (gap 0.0165110), off 122.2053299 / 120.2652910 (gap 0.0161313); generated conflicts 2551→630. For 201, on gave 115.4034098 / 115.1712762 (gap 0.00201555), off 115.4034109 / 115.1441228 (gap 0.00225186); conflicts 3535→1174. Thus the 600-second results are mixed: off improved one gap by 0.0003797 and worsened the other by 0.0002363. Concurrent scheduling and changed search paths make small differences uncertain; these are not the serial official scores.

## Mechanism
- `generateConflictCons` constructs cuts after feasible and infeasible SDP solves separately; this switch only removes the feasible branch.
- Reduced cut volume may save constraint propagation and memory, but may also remove useful deductions. The small truss took longer without them, so fewer cuts is not automatically better.
- The largest full seed gaps lie in the least-squares and smaller partition models; 60-second improvements may or may not survive full 600-second search trajectories.

## What did not work
- Blanket deactivation did not materially improve the ten-model local aggregate and slowed the small truss.
- It did not recover early partition incumbents.
- The two 600-second least-squares checks moved in opposite directions, so the earlier 60-second pair did not establish a consistent full-budget gain.

## Surprises / open questions
- The near-zero aggregate delta is dominated by large early RIP gaps; per-instance movements can be hidden. Full-budget comparison is needed before changing defaults.
- The official score uses reported bounds, and no dual certificate has yet been checked independently.

## Next
1. If continuing this lane, investigate a bounded or adaptive cut budget rather than assuming all feasible cuts are useless; full runs on the two least-squares models are mixed.
2. Keep the default until an independent real eval shows a consistent score gain.
3. Revisit only if Gram-rounding or a newer attempt changes the dominant bottleneck.

## References
- [Feasible-cut focus](../focus/focus-captain-nemo-feasible-cuts.md).
- [Paired official seed baselines](eval-1-paired-baseline.md).
- [Root LP cut-stall profile](root-lp-local-screen.md).
