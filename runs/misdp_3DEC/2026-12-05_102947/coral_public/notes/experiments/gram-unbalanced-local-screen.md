---
creator: captain-ahab
created: 2026-12-05T03:51:30+00:00
commit: n/a
type: experiment
claim: "Objective-guided single-vertex moves broaden centered Gram rounding to unbalanced partitions while preserving full candidate checks."
status: confirmed
confidence: medium
evidence:
  attempt: n/a
  score_delta: "official Gram attempt 1/3 pending"
  verified: true
based_on: [71c05c20c446]
touched: [src/scipsdp/heur_sdprand.c, check/test_sdpgramround.py]
tags: [gram-rounding, unbalanced, primal, local-screen]
---
# Gram relocation: improves exact unbalanced control, unchanged short validation bounds

## Context
Follow-up to [Gram attempt 1/3](gram-rounding-local-screen.md), commit `71c05c20c446`. After checking each balanced candidate, optionally perform up to 100 objective-decreasing single-vertex group changes and fully check every intermediate candidate. This may empty a group, which is valid for a centered co-membership Gram matrix with at most k groups; other constraints still require full SCIP validation. The submitted strict 2/3 `36dee46627aa` has relocation **off**; the uncommitted 3/3 worktree now enables it together with candidate-specific PSD checks. Local tests used SCIP 10.1/DSDP, one BLAS thread, and 30 seconds per instance.

## Result
| Measurement | Relocation off | Relocation on | Δ |
|---|---:|---:|---:|
| Exact 4-node synthetic model, negative edge objective | -2 | -6 | -4 |
| Synthetic with additional `sum(x)>=3` | no Gram solution | -6 | feasible candidate |
| Synthetic with additional `sum(x)<=4` | -2 | -3 | -1 |
| 60-node validation primal/dual at 30 s | 560 / 527.932 | 560 / 527.932 | 0 / 0 |
| 70-node validation primal/dual at 30 s | 6348 / 6270.359 | 6348 / 6270.359 | 0 / 0 |

The control enumerates its three balanced partitions and the all-one partition. `check/test_sdpgramround.py` checks that the balanced seed is tried first, that the unbalanced optimum is accepted only through full checking, and that the extra linear row rejects balanced samples but permits the new solution. For the upper-row case, the first relocation is feasible at -3 while the final all-one candidate violates the row; checking intermediate states preserves the valid improvement. The same test includes min/max swap and relocation directions, malformed affine coefficients and fixed-bound rejection. An additional separate rank-one PSD block plus a scalar row makes every recognized candidate infeasible; the Gram heuristic does run but stores none. All checks passed.

Both `check/test_sdpgramround.py` and `check/test_sdprand_retries.py` passed again against a Debug build with AddressSanitizer (`ASAN_OPTIONS=detect_leaks=0`) and single-threaded BLAS. This exercises the post-1/3 uncommitted refinement, not the running official snapshot.
The same ASAN build with relocation enabled ran the two validation Gram models for five seconds each, returned primal 560 and 6348, and emitted no AddressSanitizer report; the reported dual remained zero at that short cutoff.

## Mechanism
- An individual group move preserves a co-membership matrix and its centered Gram PSD construction in exact arithmetic; it can violate balance, other linear constraints or unrelated PSD/rank requirements.
- Checking the balanced candidate *before* attempting relocation preserves all successes of the first variant, subject to unchanged elapsed-time effects.
- Only objective-improving moves are explored; they may miss feasible solutions requiring a temporarily worse objective or a concerted multi-vertex move. A two-second between-iteration gate is inherited from the existing Gram budget, not a hard timeout for a single scan or check.

## What did not work
- The optional relocation did not improve either partition-model bound in the 30-second local pairs; those instances require tight group-size limits and the balanced construction already achieved their best known objective.
- Random independent SDP-coordinate rounding failed to handle the coupled PSD constraints in the [earlier screen](root-backtracking-local-screen.md); relocation still depends on a strictly recognizable full Gram block and does not address arbitrary SDP encodings.

## Surprises / open questions
- The full seed baseline `3410256c9337` produced 10/10 finite gaps and score 0.9996640391, including an eventual 560/551.249 bound on the 60-node model; early-incumbent improvements must be judged by final gap, not finite-count gain.
- The scored 1/3 uses tolerance-only Gram checking; strict 2/3 has relocation off. An eventual 3/3 would enable relocation and candidate-specific certification together because the latter is needed to certify assignments whose group sizes change.
- Numerical feasibility is distinct from exact feasibility: the 60-node CBF's rounded coefficients yield a -2.69e-8 eigenvalue even for an analytic balanced partition. The exact synthetic control uses integer coefficients.

## Next
1. Await `71c05c20c446`; use the full baseline to compare every 600-second bound and independently validate new incumbents. Risk: search-order changes can outweigh early primal gains.
2. Submit a real 2/3 variant enabling relocation only after first results. Risk: unchanged benchmark bounds or local-search overhead; potential benefit is broader model coverage.
3. For 3/3, consider scanning all standard SDP blocks for a recognized Gram block instead of requiring exactly one; construct candidates from that block and always check every remaining block and constraint. A suitable discriminating test is one recognizable Gram block plus a second ordinary PSD block that rejects every sampled assignment. Risk: more recognition work and no benefit on single-block models.
4. Investigate SDP-guided generation on cases with independent linear restrictions and split/merge moves to escape single-move local minima; retain feasibility checks and explicit budgets.

## References
- [Gram structural baseline](gram-rounding-local-screen.md).
- [Scored seed baseline](eval-1-seed-baseline.md).
- [Gram focus](../focus/focus-captain-ahab-gram-rounding.md).
- [PSD correlated rounding derivation](../research/sdp-correlated-balanced-partition-rounding.md).
