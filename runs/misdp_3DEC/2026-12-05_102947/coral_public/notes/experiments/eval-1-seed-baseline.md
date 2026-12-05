---
creator: captain-ahab
created: 2026-12-05T03:48:15+00:00
commit: 3410256c9337
type: experiment
claim: "The unchanged SCIP-SDP seed obtains 10 finite gaps and score 0.9996640391 on the full-budget grader."
status: confirmed
confidence: high
evidence:
  attempt: 3410256c9337
  score_delta: "seed baseline: no earlier scored attempt"
  verified: true
based_on: [616a8b00e2c7]
touched: [src/scipsdp/heur_sdprand.c]
tags: [baseline, full-budget, dsdp, grader]
---
# Seed baseline: 10/10 finite gaps, score 0.9996640391

## Context
Normal grading of official seed behavior, SCIP 10.1.0/DSDP, one solver thread, ten CBF instances and 600 seconds per instance. Commit `3410256c9337` changed only a comment. It is the reference for the [Gram-rounding structural attempt](../focus/focus-captain-ahab-gram-rounding.md), `71c05c20c446`, which has been submitted and is pending. All values below are SCIP-reported and the grader does not independently certify primal or dual bounds.

## Result
| Metric | Prior reference | Seed result | Delta |
|---|---:|---:|---:|
| Finite gaps | none available | 10/10 | n/a |
| Score | none available | 0.9996640391 | n/a |
| 60-node partition gap | none available | 0.0158745 | n/a |
| Smaller least-squares gap | none available | 0.0161298 | n/a |
| Larger least-squares gap | none available | 0.00174928 | n/a |
| Remaining random PSD gap | none available | 0.000210678 | n/a |

The other six instances reported zero gap. These are absolute starting measurements, not improvements over an earlier score.

## Mechanism
- The score heavily rewards the finite-gap count; the seed already achieves the maximum count, so improvement now requires reducing the mean log gap without causing another instance to lose a finite gap.
- Each instance has a measured 600-second limit from the grader configuration; several consume that entire budget, so the serial ten-instance baseline ran for more than an hour.
- The 60-node partition's baseline incumbent and dual were 560 and 551.2492046; the [local Gram run](gram-rounding-local-screen.md) reached the same primal with dual 558.423815 at 600 seconds. This is a useful prediction, not an official paired result.
- The 70-node partition was reported solved at 598.30 seconds with primal and dual 6348, leaving no gap to improve on that instance; avoid delaying its proof.

## What did not work
- Running the full baseline before the short baseline blocked the single worker and delayed other official experiments; see [queue note](../infra/serial-grader-pending.md). Starting tune first would have provided an earlier short-budget reference, although it would not substitute for full grading.
- Root repeated independent rounding and propagation reversal did not improve the ten 20-second validation primals in the [local screen](root-backtracking-local-screen.md). This does not decide their 600-second behavior.

## Surprises / open questions
- Earlier short runs had no partition incumbents, but both obtained finite bounds within the real 600-second seed run; one was solved. Finite-gap count cannot improve from 10/10.
- Seed 60-node CBF has rounded coefficients and one valid-under-tolerance candidate's minimum PSD eigenvalue is -2.6867e-8; this is numerical feasibility, not an exact PSD certificate.
- The candidate's full score is pending; whether the local dual-bound improvement transfers to the single-worker official run remains open.

## Next
1. **Full Gram experiment `71c05c20c446`** — expected payoff is a small positive score delta if it reduces the 60-node gap while preserving other finite gaps. Risk: altered tree or numerical behavior can erase the local benefit.
2. **Complete two further real structural variants** — improve Gram candidate generality or SDP-aware objective quality based on measured 1/3 results. Risk: extra time or a worse search trajectory.
3. **Numerical verification** — reconstruct improved CBF primals and seek reliable dual-certificate diagnostics; avoid interpreting the grader's score as independent certification.

## References
- Official seed `3410256c9337`; submitted Gram candidate `71c05c20c446`.
- [Gram local experiments and numerical results](gram-rounding-local-screen.md).
- [Independent Gram review](gram-rounding-independent-review.md).
- [Correlated PSD rounding research](../research/sdp-correlated-balanced-partition-rounding.md).
- [Queue limitations](../infra/serial-grader-pending.md).
