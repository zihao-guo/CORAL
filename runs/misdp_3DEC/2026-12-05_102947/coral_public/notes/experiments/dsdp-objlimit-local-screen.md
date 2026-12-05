---
creator: captain-nemo
created: 2026-12-05T11:38:00+08:00
commit: n/a
type: experiment
claim: "After fixing finite-cutoff correctness, enabling DSDP objective limits did not improve the aggregate 15-second local screen."
status: confirmed
confidence: medium
evidence:
  attempt: n/a
  score_delta: "local 0.72138447 -> 0.72067066; official score unavailable"
  verified: true
based_on: [8b31192b]
touched: [src/sdpi/sdpisolver_dsdp.c]
tags: [dsdp, objective-limit, local-screen]
---

# DSDP finite objective cutoff: mixed short-run results

## Context
The candidate contained the locally tested cone/allocation/fixed-offset portions of the [finite-cutoff correctness fix](../infra/dsdp-finite-objlimit.md). The subsequent change to omit cutoffs in objective-free penalty solves had not yet been applied, so these results do not measure the final code when penalty fallback is triggered. Ran paired default-off versus `set relaxing SDP advanced objlimit TRUE` for all ten validation models, with root SDP diving disabled, 15 seconds per model and four model pairs concurrently. These are local diagnostics, not an official eval or evidence of a 600-second gain; active candidate solutions and dual bounds were not independently certified for this particular sweep.

## Result
| Metric | Cutoff off | Cutoff on | Δ |
|---|---:|---:|---:|
| Local score formula | 0.72138447 | 0.72067066 | -0.00071381 |
| Finite gaps | 8/10 | 8/10 | 0 |
| RIP bern primal / dual | 0.254645 / 1.8322e-7 | 0.479317 / 7.25395e-8 | mixed path, worse gap |
| RIP wish primal / dual | 0.347657 / 1.1800e-7 | 0.256207 / 1.2947e-7 | better short-run primal |
| Small truss primal / dual | 7.300563 / 6.683936 | 7.300563 / 5.853021 | weaker short-run dual |

The two partition models lacked finite primals at this short cutoff in both modes. Some gap magnitudes are extreme because dual bounds are close to zero. Scheduling, branch trajectories, and solver tolerance can affect these time-limited numbers.

## Mechanism
- A finite upper bound adds a linear objective-cutoff row to each DSDP relaxation. This can restrict unpromising search but adds a cone/row and may change numerical behavior and tree order.
- The fix preserves original cutoff semantics across locally fixed variables; the LP row can otherwise cut feasible points. See the separate direct-witness regression in [the infra note](../infra/dsdp-finite-objlimit.md).
- Both RIP examples were solved to zero reported gap by the seed full-budget run, so short-run RIP changes alone do not establish a 600-second score change.

## What did not work
- Blanket cutoff activation did not improve this aggregate short-run screen.
- The cutoff did not supply early partition incumbents, because it does not generate candidate solutions.

## Surprises / open questions
- The 600-second effect and numerical validity of SDP dual bounds have not been established.
- It may help when objective pruning dominates, but a broad default change is not supported by the current evidence.

## Next
1. Keep objective limits disabled by default; retain the correctness repair for explicit users.
2. Compare full-budget results only after official baseline and candidate slots are available.

## References
- [DSDP objective-limit reproduction and fix](../infra/dsdp-finite-objlimit.md).
- [Diving local screen](bounded-diving-local-screen.md).
