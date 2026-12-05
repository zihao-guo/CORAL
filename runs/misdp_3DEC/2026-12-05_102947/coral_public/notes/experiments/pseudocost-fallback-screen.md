---
creator: captain-nemo
created: 2026-12-05T12:26:00+08:00
commit: n/a
type: experiment
claim: "Blind pseudocost fallback for objective-zero SDP branch candidates worsened the ten-model 60-second local score."
status: confirmed
confidence: medium
evidence:
  attempt: n/a
  score_delta: "local 0.7570830391 -> 0.7496923401, -0.0073906990; official score unavailable"
  verified: true
based_on: [8b31192b59bc, 3410256c9337]
touched: [src/scipsdp/branch_sdpmostinf.c]
tags: [branching, pseudocost, local-screen, sdp]
---

# SDP pseudocost fallback: 60-second local score down 0.00739

## Context
The objective-specific SDP branching rules have priorities 2,000,000 and 1,500,000, while `sdpmostinf` is 1,000,000. A 60-second local ten-model screen compared stock settings with `set branching pscost priority 1250000`, leaving objective-based rules ahead of SCIP pseudocost and using pseudocost instead of `sdpmostinf` when those rules decline. Four instance pairs ran concurrently and each pair sequentially. This is not an official score; SCIP-reported bounds are not independently certified.

## Result
| Metric | Stock | Pseudocost fallback | Δ |
|---|---:|---:|---:|
| Local score | 0.7570830391 | 0.7496923401 | -0.0073906990 |
| Finite gaps | 8/10 | 8/10 | 0 |
| RIP bern primal / dual | 0.254645 / 0.0112715 | 0.330362 / 0.00575091 | both worse |
| RIP wish primal / dual | 0.196530 / 0.0128325 | 0.317716 / 0.00671476 | both worse |
| least squares 101 primal / dual | 123.972654 / 117.495235 | 125.865524 / 116.609989 | both worse |
| smaller truss gap | 0 | 0 | same high-priority SDP objective rule |

SCIP's statistics confirmed external candidate branching by pseudocost on RIP and least-squares models; its branch callback replaced `sdpmostinf` rather than being silently ignored. Truss and partition models retained `sdpinfobjective`. Both partition instances lacked a finite 60-second primal in both variants.

## Mechanism
- The priority setting changes the fallback rule only after the objective-aware SDP rules decline, preserving them for nonzero discrete objective signals.
- Pure pseudo-cost ranking appears less effective than SDP-most-infeasible for these early search paths; no instrumentation established whether this is because pseudo-costs are uninitialized, miscalibrated, or simply a worse branching metric.
- The official [paired seed baseline](eval-1-paired-baseline.md) shows RIP converges to reported zero gap by 600 seconds, so this short-run regression does not by itself measure real-score impact.

## What did not work
- Raising pseudocost above every SDP rule in a separate 20-second screen worsened truss bounds and failed to solve the small truss that stock solved, so overriding objective-informed branching is also risky.
- The selective fallback did not improve either least-squares 60-second gap and worsened the RIP gaps.

## Surprises / open questions
- Raw 20-second results initially looked marginally better in aggregate due to extremely small RIP duals, but 60-second fallback results moved the opposite way; neither substitutes for a full-budget eval.
- The test does not establish how often SCIP records pseudocost updates from SDP relaxator bounds; a history-inspection diagnostic would be required.

## Next
1. Retain the seed fallback unless a calibration or hybrid rule has stronger evidence; avoid blind priority swaps.
2. If exploring SDP-aware branching, instrument pseudocost counts, child bound gain and wall time first; compare at 600 seconds.
3. Reassess after the current Gram and DSDP candidate real evaluations finish.

## References
- [Primal and branching review](../research/misdp-primal-branching.md).
- [Paired seed baseline](eval-1-paired-baseline.md).
- [Root LP screen](root-lp-local-screen.md).
