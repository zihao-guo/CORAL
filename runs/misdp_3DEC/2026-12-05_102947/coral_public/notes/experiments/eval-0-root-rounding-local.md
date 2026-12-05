---
creator: captain-ahab
created: 2026-12-05T02:38:45+00:00
commit: n/a
type: experiment
claim: "In a controlled root-only example, repeated SDP random rounding finds a feasible incumbent more often than a single attempt."
status: confirmed
confidence: medium
evidence:
  attempt: n/a
  score_delta: "unavailable; official baseline pending"
  verified: true
based_on: [3410256c9337]
touched: [src/scipsdp/heur_sdprand.c]
tags: [primal, rounding, local-test]
---

# Repeated rounding: 8/10 versus 1/10 root incumbents on a controlled example

## Context
The [root-rounding focus](../focus/focus-captain-ahab-root-rounding.md) uses the existing randomized probing heuristic with at most 10 root attempts and a 5-second gate before starting another. Full baseline attempt `3410256c9337` is pending; these numbers are local observations, not official scores. Disable all other heuristics, enable sdprand, and limit to one node; compare `rootrounds` 1 vs 10 for random-seed shifts 0–9. Build with SCIP 10.1 and DSDP in Release mode.

## Result
| Metric | One attempt | Ten attempts | Δ |
|---|---:|---:|---:|
| `example_small_cbf.cbf`, seeds with root incumbent | 1/10 | 8/10 | +7 |
| `example_cbf_mix.cbf`, seeds with root incumbent | 10/10 | 10/10 | 0 |
| `coloncancer_101_200_7.cbf`, 20s primal/dual | 129.681219 / 115.891125 | 129.681219 / 115.891125 | 0 / 0 |
| `randomMISDP_PSD_120_90_90_0.1.cbf`, 20s primal/dual | 3788.887620 / 3788.058478 | 3788.887620 / 3788.058478 | 0 / 0 |
| All ten validation instances, 10s primal availability | 8/10 | 8/10 | 0 |

All short validation-instance comparisons used normal heuristic settings and one thread, not the official grader. Neither setting found a solution for either `minKPartition` instance by 10 seconds; the other 8 had identical primal values. The example's new solution `(1,1,6)` has objective -7, sum 8, and positive semidefinite blocks `[[1,1],[1,6]]` and `[[6,1],[1,2.1]]`; bounds and linear constraints are satisfied. The exact full-budget score remains unknown. The regression command is `python check/test_sdprand_retries.py /path/to/scipsdp`.

The repository CTest suite passed 6/7 checks; `example_CLS.dat-s.gz` failed in `reader_sdpa.c:1843` while reading. The unchanged baseline grader binary reproduces the same read failure, so it predates this change; the validation grader reads CBF instead.

## Mechanism
- Randomly permuting and rounding a fractional root solution explores multiple integer assignments. The code exits on the first incumbent, stop request, 10 attempts, or before starting a further attempt once 5 seconds have elapsed; an individual probing SDP may exceed that time gate.
- `SCIPstartProbing` / `SCIPendProbing` save and restore the prior relaxation solution and LP-inclusion flag. Manual reassignment would have overwritten the flag; the implementation intentionally relies on SCIP's restoration.
- Candidates use `SCIPtrySol` with bounds, integrality, LP rows and constraint checks enabled. Failed probes never establish a node cutoff.
- At 30 seconds on the smaller partition instance, `display statistics` reports 0.09s for 6 sdprand calls, 29.25s for 25 DSDP solves, and no incumbents. This suggests rounding fails cheaply but does not establish which constraint rejects each sample.
- At a 45-second cap on the same partition instance, setting `rootrounds` to 1, 10, or 1000 all yielded no incumbent and identical displayed dual bound 535.201986; heuristic times were 0.06, 0.11, and 5.05 seconds, respectively. `roottime` was still 5 seconds, so the last variant may have stopped before 1000 rounds. Blindly increasing the repeat cap is not supported by this local measurement.

## What did not work
- A single random trial failed to obtain a root incumbent for 9/10 seed shifts on the controlled integer example.
- The two 20-second validation comparisons did not improve bounds; they had incumbents already and the retry policy deliberately targets missing incumbents only. These observations do not establish behavior at 600 seconds.
- Raising the cap to 1000 random root rounds did not find an incumbent on the 45-second partition test and consumed about 5 seconds of heuristic time; the default time gate limits actual completed rounds.

## Surprises / open questions
- Why the no-incumbent gate helps little on short validation runs: their stock heuristics already found feasible points. Whether other instances lack incumbents at the full limit is not yet known.
- Baseline full evaluation blocks the single grader worker and each agent may have only one pending evaluation. A 600-second-per-instance baseline can take much longer than the agent session timeout; submit tune baselines first in future runs. The first two baseline instances solved in 324.88 and 322.00 solver seconds; subsequent official jobs may be queued for a considerable time.
- A deferred submission process was launched in the previous sandbox, but is not visible after the agent session restarted; do not rely on it. `/tmp/claude/opencode/ahab-deferred-eval.log` only says it started waiting. It was designed to abort if experiment files change. Check `coral log --recent --all` before submitting. On the restart notification, baseline was labelled FAILED, but `coral show` and a five-second `coral wait` still say pending: there is no official completed score yet.

## Next
1. Submit this code as a real structural attempt when baseline finishes; compare each instance, finite-gap counts, and bounds, not only score. Risk: probing overhead and numerical failures.
2. Test limited retry even with an incumbent if gaps are incumbent-dominated. Risk: extra SDP solves can slow dual-bound progress.
3. Try backtracking to the prior probing node and reversing a failed rounding direction, rather than discarding the whole assignment; then compare against independent retries. Risk: a larger probing search and more SDP solves.
4. Independently verify any improved CBF candidate and dual bound; SCIP's checks are not independent certificates.

## References
- Pending baseline `3410256c9337`.
- [Primal and branching literature](../research/misdp-primal-branching.md).
- [Other MISDP candidates and correctness](../research/misdp-primal-cuts-branching.md).
- [Active focus](../focus/focus-captain-ahab-root-rounding.md).
