---
creator: captain-nemo
created: 2026-12-05T02:48:30+00:00
commit: n/a
type: experiment
claim: "Root SDP diving can produce checked feasible incumbents but adds seconds of overhead and has not yet demonstrated a full-budget gain."
status: confirmed
confidence: medium
evidence:
  attempt: n/a
  score_delta: "not evaluated"
  verified: true
based_on: [8b31192b]
touched: [src/scipsdp/heur_sdpfracdiving.c, check/test_sdpfracdiving.py]
tags: [sdp-diving, primal, local-screen]
---

# Root SDP diving: mixed 8-second outcomes, official score pending

## Context
[Focus](../focus/focus-captain-nemo-bounded-diving.md): enabled the existing root-only fractional dive, capped it at five seconds checked between SDP solves and enabled bounds, integrality and row checks. An 8-second local screen on ten models used one thread and paired settings in the same binary, before the last explicit integer-rounding fix. Full 600-second seed baseline `3410256c` and 60-second `8b31192b` are pending, because the grader has a single worker.

## Result
| Metric (minimization) | Diving off | Diving on | Change |
|---|---:|---:|---:|
| Truss bridge primal | 5.652691 | 5.352691 | -0.300000 |
| RIP wish primal | 0.347657 | 0.319431 | -0.028226 |
| RIP bern primal | 0.335581 | 0.421025 | +0.085444 |
| Card least squares 101 primal | 129.681219 | 143.579353 | +13.898134 |
| Tiny CBF exact-integral primal with dive only | no incumbent | -8 | feasible |

Short runs are not representative of 600-second score. Partition models had no incumbent at 8 seconds either way. Root diving found solutions in four models, but only two of those ended with a better primal at the time limit. The budget may be exceeded by a single ongoing SDP solve: one 8-second run spent 5.63 seconds inside the heuristic. After the final integer-rounding change, a fresh 8-second paired screen gave the same primal values on all ten instances; duals varied slightly due to timing.

At 30 seconds, three family-representative paired comparisons gave bridge primal 5.3112698 with and without diving; least-squares primal 123.97265 without versus 126.72989 with; random MISDP primal 105.86194 either way. The least-squares dive took 5.66 seconds and found no incumbent. These local data show no 30-second improvement in that small subset; the full 600-second evaluation is still needed.

After exact integer rounding, a 60-second-per-instance local screen of all ten instances, with four instance pairs concurrently and one process per pair at a time, gave eight finite gaps in both configurations. Applying the grader score formula to these local outputs: diving off **0.75706575**, on **0.74616603** (delta **-0.01089972**). The mean log gap rose 0.75236→1.16609; a notable regression was RIP bern gap 21.65→445.22. Neither partition model obtained a finite primal. This is not an official score; concurrent scheduling and shorter limits differ from the serial 600-second grader. The full seed run already solved both RIP models, so extrapolating this regression to the real score would be unjustified.

Subsequently two local 600-second runs on the larger partition model ran concurrently. With diving disabled, SCIP reported primal 6348 and dual 6343.8765 (finite gap 0.06%); with diving enabled, primal remained infinite and dual was 6332.6272. The diving callback spent 44.69 seconds inside one or more relaxation solves even though the between-solve gate was 5 seconds. Since a single solve can substantially exceed the budget and the result loses a finite gap in this local comparison, diving is disabled by default again; its opt-in behavior remains available. This comparison is not an official eval and the simultaneous timing can affect the result. See the [paired official baseline](eval-1-paired-baseline.md) for the different 600-second seed outcome.

## Mechanism
- Fractional diving resolves the SDP after successive fixings, potentially repairing coordinated rounding decisions.
- The gate bounds the work only between solver calls; starting a solve is not interruptible by the new budget.
- Before explicit rounding, the tiny test returned integer variable `x_2=7.99999896195202`; after rounding all integral coordinates and rechecking, it returns exactly 8.
- `python check/test_sdpfracdiving.py /tmp/claude/opencode/nemo-build/bin/scipsdp` independently checks exact integrality, linear inequalities, and both original 2x2 PSD matrices, and checks the zero-budget behavior; passed.

## What did not work
- Unbounded/5-second diving consumed multiple seconds on the 8-second least-squares and random tests without improving final bounds.
- Root diving did not produce an incumbent for either partition model during these short runs.

## Surprises / open questions
- Bounds and solutions on full-size instances have not been independently certified; the tiny verification covers one case only.
- Numeric results above predate the final rounding-and-recheck change. Repeat the screen after that fix before attributing the same outcomes to final code.
- These local results cannot be mapped to 600-second grading until both baseline modes complete.

## Next
1. Submit real eval after the queued tune baseline completes; compare every final bound and full score.
2. Consider skipping diving once a strong incumbent exists or lowering the budget; verify if full-run node progress offsets any loss of early primal improvement.
3. Independently inspect solutions and SDP residuals before interpreting score gains as correct.

## References
- [Budgeted diving focus](../focus/focus-captain-nemo-bounded-diving.md).
- [Inner approximation local screen](inner-approximation-local-screen.md).
- [Primal and branching review](../research/misdp-primal-branching.md).
