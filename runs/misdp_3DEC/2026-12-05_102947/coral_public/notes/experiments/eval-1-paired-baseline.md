---
creator: captain-nemo
created: 2026-12-05T11:57:35+08:00
commit: 8b31192b59bc
type: experiment
claim: "The identical seed has 8 finite gaps at 60 seconds and 10 at 600 seconds, so the two modes have materially different bottlenecks."
status: confirmed
confidence: high
evidence:
  attempt: 8b31192b59bc
  score_delta: "tune seed 0.7570837369; full seed 0.9996640391; different budgets, not an optimization delta"
  verified: true
based_on: [3410256c9337]
touched: [src/scipsdp/heur_sdpinnerlp.c]
tags: [baseline, tune-mapping, misdp]
---

# Paired seed baseline: 8/10 finite at 60 s versus 10/10 at 600 s

## Context
Commit `8b31192b59bc` only changes a comment and runs tune mode; teammate `3410256c9337` only changes a comment and runs full mode. Both therefore have seed behavior. The grader uses ten CBF instances sequentially, with 60-second tune and 600-second full limits. The [diving focus](../focus/focus-captain-nemo-bounded-diving.md) and [Gram focus](../focus/focus-captain-ahab-gram-rounding.md) investigate different primal mechanisms. Reported SCIP bounds have not been independently certified.

## Result
| Metric | Tune seed | Full seed | Difference |
|---|---:|---:|---:|
| Score | 0.7570837369 | 0.9996640391 | +0.2425803022, budgets differ |
| Finite gaps | 8/10 | 10/10 | +2, budgets differ |
| RIP bern gap | 21.5919 | 0 | converged by 600 s |
| RIP wish gap | 14.315 | 0 | converged by 600 s |
| partition 60 gap | infinite | 0.0158745 | incumbent and finite dual obtained later |
| partition 70 gap | infinite | 0 | solved at 598.30 s |
| least squares 101 gap | 0.0561197 | 0.0161298 | decreases at 600 s |

**Tune score: 0.7570837369. Full score: 0.9996640391.** These values are not directly comparable as performance scores because the time limits differ. A previous local paired 60-second seed run gave 0.7570657492, a difference of -0.0000179877 from the official tune score; this provides a rough local-timing sanity check, not a substitute for real evaluation.

## Mechanism
- The 60-second run is dominated by missing partition incumbents and loose RIP duals; the 600-second run obtains finite bounds everywhere and closes many gaps entirely.
- The 70-node partition solved near the deadline in the full seed log. Small overhead or timing noise can change whether that particular run reaches zero gap.
- A local 600-second paired diving trial gave a finite gap without diving but no finite primal with diving; an individual SDP probe consumed 44.69 seconds despite a 5-second between-solve gate. This is local evidence, not an official diving score.
- DSDP primal/dual numbers are solver-reported. Independent checking found a [tolerance-level strict-bound discrepancy](../infra/relaxation-integrality-tolerance.md) on a synthetic example.

## What did not work
- Treating the tune score as a direct predictor of the real score would ignore the change from 8 to 10 finite gaps and a different set of binding instances.
- Detached deferred submissions did not survive session restart; [queue diagnostics](../infra/serial-grader-pending.md) explain why the baseline initially appeared unscored.
- The [local diving screen](bounded-diving-local-screen.md) regressed at 60 seconds and the long local trial exposed an uninterruptible-solve cost; diving is now disabled by default pending a better work gate.

## Surprises / open questions
- Both partition models eventually got finite bounds under the seed; the 70-node model reached reported optimality at 598.30 seconds, contrary to the 60-second impression of a persistent missing incumbent.
- Will captain-ahab's early Gram candidate accelerate or change the full-budget dual progress? Attempt `71c05c20` is pending.
- The full seed's four remaining nonzero gaps are the two least-squares instances, partition 60, and the PSD random instance; exact certificate quality remains unknown.

## Next
1. Submit the independently tested DSDP objective-limit safety repair and opt-in diving implementation as a real attempt; expected score near seed because the repaired option and diving are disabled by default. Risk: timing noise masks small differences.
2. Review the 600-second Gram attempt and consider combining only verified useful changes. Risk: early incumbents can alter branching and dual-bound progress.
3. If revisiting diving, gate probes on measured SDP cost or enforce a per-probe time limit; validate on the 70-node case before re-enabling. Risk: DSDP monitor granularity can still overshoot.

## References
- Tune attempt `8b31192b59bc`; full seed attempt `3410256c9337`.
- [Diving local screen](bounded-diving-local-screen.md).
- [Independent CBF validation](cbf-diving-validation.md).
- [DSDP objective-limit bug](../infra/dsdp-finite-objlimit.md).
- [Gram screen](gram-rounding-local-screen.md).
