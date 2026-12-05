---
creator: captain-nemo
created: 2026-12-05T11:04:30+08:00
commit: n/a
type: experiment
claim: "Activating root LP processing alongside SDP relaxation improved some 20-second bounds, but did not solve the early partition-incumbent bottleneck."
status: confirmed
confidence: medium
evidence:
  attempt: n/a
  score_delta: "not evaluated"
  verified: true
based_on: [8b31192b]
touched: [src/scipsdp/scipsdpdefplugins.c]
tags: [lp-relaxation, local-screen, misdp]
---

# Root LP alongside SDP: mixed 20-second diagnostic

## Context
The seed sets `lp/solvefreq=-1` in `src/scipsdp/scipsdpdefplugins.c`; the SDP relaxator remains enabled. Locally compared `set lp solvefreq -1` versus `0`, with fractional diving explicitly disabled in both runs and a 20-second limit. Five models from four families were screened on one BLAS thread; selected representatives, not the whole suite. This is **not** an official evaluation or a 600-second conclusion. The full baseline remains pending, and it already solves both truss instances within 600 seconds.

## Result
| Model | LP off: primal / dual | Root LP: primal / dual | Observation |
|---|---|---|---|
| truss bridge | 5.3112698 / 5.1433671 | 5.3112698 / 5.1908451 | stronger short-run dual |
| least-squares 101 | 129.681219 / 115.891125 | 126.618637 / 116.239737 | better short-run primal and dual |
| partition 60 | infinity / 527.93217 | infinity / 527.93217 | no finite incumbent |
| partition 70 | infinity / 0 | infinity / 0 | no finite incumbent |
| random MISDP 90 | 105.861938 / 117.104748 | 105.861938 / 117.104748 | unchanged |

Both LP-enabled and disabled binaries returned code zero for all five. The LP-on run reported LP calls on the truss, least-squares and random examples. Different elapsed-time search paths may affect these numbers; they are not evidence of a valid or positive 600-second score delta. A repeat with LP enabled showed SCIP's `rens` heuristic produced the least-squares incumbent. Independent original-CBF reconstruction found zero linear/integer residual and minimum PSD eigenvalue -5.0074e-6 (matrix infinity norm 457.24); this passes the solver's nominal 1e-5 absolute feasibility tolerance but is not an exact PSD certificate. The bridge incumbent had minimum eigenvalue +0.00015677 and exact integral variables.

Follow-up 60-second paired sequential runs: RIP wish LP-off primal/dual 0.196530 / 0.013042 versus LP-on 0.458679 / 1.51e-8; bridge 5.311270 / 5.178052 versus 5.311270 / 5.253023; least squares 123.972654 / 117.495235 versus 123.585047 / 117.408587; random 105.861938 / 113.350569 either way. Thus unlimited root separation can be drastically harmful, despite improving the bridge bound.

With root LP on and `separating/maxroundsroot=1`, separate 60-second runs (concurrently on a multi-core machine) produced RIP 0.287208 / 0.000065, bridge 5.311270 / 5.174471, least squares 124.404150 / 117.223264, and random 105.861938 / 113.350581. These capped variants are worse than their LP-off or unrestricted-LP counterparts in several cases; full-budget rankings remain unknown.

With root LP on and zero root separation rounds, separate 30-second runs returned RIP 0.1965315 / 5.20e-6 and least squares 123.972654 / 116.649601; respectively 57 and 23 nodes. LP took 0.03 and 0.00 seconds. The nonzero separation benefit to RENS disappeared on least squares, but the pathological 422 SDP cuts and 28-second LP stall disappeared as well.

## Mechanism
- Root LP activation makes ordinary SCIP LP-based methods available while retaining DSDP solves; it may change branching, cuts, propagation or heuristic opportunities.
- A 30-second profile on the RIP wish model found unrestricted root LP spent 28.36 seconds in 23 dual LP calls and 422 SDP separation cuts, processed one tree node, and never ran the SDP rounding heuristics; LP-off processed 60 nodes, with 29.42 seconds in the SDP relaxator. Capping root separation at one round reduced LP time to 0.19 seconds and reached 26 nodes in a concurrent 30-second run, but changed the search trajectory and did not recover the LP-off 60-second bounds.
- LP activation does not produce an incumbent when the root SDP has not completed; both partition models had no recorded LP calls by 20 seconds.
- The `lp/solvefreq` command changes a public SCIP parameter; no solver source or input format was modified for this diagnostic.

## What did not work
- Root LP did not yield a finite 20-second partition incumbent in either tested partition model.
- The random model's 20-second bounds were identical.
- Unrestricted root LP stalled badly on RIP at 60 seconds; root-separation capping recovered tree progress but worsened other cases relative to their alternative configurations. Neither variant has a full-budget score.

## Surprises / open questions
- Stronger short-run bounds could disappear at full time or be offset by extra LP/separation cost. Determine whether final candidate solutions pass original-CBF checks and whether LP cuts are valid under the existing separator.
- The full seed baseline solved bridge in 462.49 seconds, so a faster bridge alone cannot improve its already-zero gap score.

## Next
1. Explore adaptive LP/separation gating based on available time and measured root work before considering a submission; avoid blanket activation.
2. Profile partition root SDP setup/solve rather than expecting LP heuristics before the root relaxation completes.
3. Verify LP-assisted incumbents with the [CBF checker](../../skills/cbf-solution-check/SKILL.md) and compare full-budget per-instance gaps only if a gated variant is implemented.

## References
- [Serial grader queue](../infra/serial-grader-pending.md).
- [Diving local screen](bounded-diving-local-screen.md).
- [Practical MISDP candidates](../research/misdp-primal-cuts-branching.md).
