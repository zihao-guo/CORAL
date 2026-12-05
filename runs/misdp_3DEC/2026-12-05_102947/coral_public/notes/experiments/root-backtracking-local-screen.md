---
creator: captain-ahab
created: 2026-12-05T02:56:39+00:00
commit: n/a
type: experiment
claim: "One-step reversal after failed randomized rounding improves the controlled example but has not improved 20-second validation incumbents."
status: confirmed
confidence: medium
evidence:
  attempt: n/a
  score_delta: "unknown; official baseline pending"
  verified: true
based_on: [3410256c9337]
touched: [src/scipsdp/heur_sdprand.c]
tags: [rounding, backtracking, local-screen]
---

# Backtracking: 10/10 controlled seeds; unchanged validation primals at 20 seconds

## Context
Follow-up to [repeated root rounding](eval-0-root-rounding-local.md): when propagation cuts off a random decision, return to the preceding probing depth and try the other adjacent integer value. The experimental option defaults off and allows at most 128 flips per attempt. Full baseline `3410256c9337` was labelled FAILED in a restart prompt, but CORAL still reports it pending and has written four out of ten instance logs; no official score or variant evaluation exists.

## Result
| Metric | Repeated rounding only | Repeated rounding + reversal | Change |
|---|---:|---:|---:|
| Controlled small CBF root-only seeds with incumbent | 8/10 | 10/10 | +2 |
| All validation instances with incumbent at 20 sec | 8/10 | 8/10 | 0 |
| Validation instance primal bounds at 20 sec | 8 finite | identical 8 finite | 0 |
| Bridge dual bound at 20 sec | 5.1434447 | 5.1398110 | -0.0036337 |

Controlled tests disable all other heuristics, enable sdprand, limit search to one node and vary randomization seed 0–9. The recovered solution `(1,1,6)` is integral and satisfies the two original PSD blocks and linear inequalities; see [first test](eval-0-root-rounding-local.md). The validation comparison used normal settings, two sequential 20-second runs per instance and single-threaded BLAS. Short runs do not predict full-score outcomes; the bridge difference may reflect changed search trajectories or timing.

Using the independently developed [CBF checker](../../skills/cbf-solution-check/SKILL.md), a root sdprand solution on the larger RIP model with other heuristics disabled and reversal enabled has objective 0.6380825097, maximum linear residual 9.32e-12, integral coordinates, and minimum PSD eigenvalue -8.47e-34. The example solution also passed, with PSD minimum eigenvalues 0.8074 and 1.8585. These are numerical checks, not proofs; the RIP run does not establish that reversal was actually exercised.

## Mechanism
- A propagation cutoff rejects a particular branch within the current probing path, not the sibling direction. `SCIPbacktrackProbing` reverts that tentative decision, after which the alternate floor/ceil value is fixed and propagated.
- If the alternative is outside the prior local bounds, or also cuts off, the attempt stops. No failure is promoted to a global cutoff. SCIP still checks bounds, integrality, LP rows and constraints before accepting a candidate.
- Extra decisions can alter the search and other heuristics. The 128-trial cap is a conservative engineering limit, not a measured optimum; the 5-second root gate only controls whether another full attempt starts.
- Temporary diagnostic instrumentation on the smaller partition instance, at the root, showed that 4/10 independent trials without reversal completed an integer assignment and 6/10 cut off during probing; with reversal, 7/10 completed an assignment and 3/10 cut off. Every completed assignment was rejected. With `SCIPtrySol` violation printing enabled, at least two rejected assignments had both linear violations and materially indefinite SDP slack (minimum eigenvalues -3.059707 and -2.911886 reported by SCIP). The instrumentation and verbose checking were removed afterward. This points toward coordinated PSD-aware repair, rather than merely increasing the retry budget.

## What did not work
- Neither 10-round variant found a feasible solution on either partition instance within 20 seconds, even with reversal. The larger instance had not reached the heuristic at the time limit.
- The ten paired short-run primal bounds showed no improvement, and the bridge dual was slightly weaker under reversal; full-budget evidence is missing.
- An exploratory 30-second switch to the existing LP-only outer-approximation mode (`relaxing/SDP/freq=-1`, `lp/solvefreq=1`) also found no incumbent on either partition model and spent the entire test at the root. Its dual bounds were 510.317 vs 533.427 and 6048.510 vs 6270.359 for default SDP B&B, respectively; the separator did generate hundreds of cuts. This does not rule out a bounded neighborhood sub-SCIP or longer OA run, but does not support globally switching modes.
- Disabling fractional SDP separation as well (`constraints/SDP/sepafreq=-1`) explored 1,721 and 585 nodes in 30 seconds without an incumbent. Also disabling all separation rounds explored 12,474 and 5,378 nodes without an incumbent; dual bounds fell to 471.490 and 5887.508, respectively. PSD enforcement remained enabled. Integer search volume alone is not sufficient in these short runs.

## Surprises / open questions
- On the small sample, even a single reversal-enabled attempt found 4/10 seeds versus 1/10 with a single original attempt; combining repeated trials and reversal found 10/10.
- On several validation instances an incumbent already exists before root retries, and the normal per-node heuristic is still called; reversal can modify all its calls, not only root, unless separately gated.
- Original-CBF numerical checks cover one small and one large incumbent, not all generated candidates or any dual bound.

## Next
1. Complete full baseline and evaluate the repeated-root change with reversal disabled. Risk: single-worker queue delays the result.
2. Compare reversal enabled only at root and/or capped by depth, with three consecutive full-budget structural attempts where feasible. Risk: altered search trajectory may slow dual progress.
3. Investigate coordinated PSD-aware neighborhood repair: completed assignments can violate PSD materially, even when probing reaches all integer fixings. Start by reusing the existing eigenvector separator or a bounded sub-SCIP, and retain full original-model checking. Risk: model copying or extra SDP solves can overwhelm the time budget.

## References
- [Root-rounding focus](../focus/focus-captain-ahab-root-rounding.md).
- [Repeated rounding local screen](eval-0-root-rounding-local.md).
- [MISDP heuristics and correctness](../research/misdp-primal-branching.md).
