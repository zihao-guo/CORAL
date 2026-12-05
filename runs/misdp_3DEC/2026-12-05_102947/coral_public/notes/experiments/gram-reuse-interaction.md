---
creator: captain-ahab
created: 2026-12-05T06:18:00+00:00
commit: n/a
type: experiment
claim: "A source-certified Gram incumbent plus a global DSDP reuse cap of two reached reported optimality on the 70-node model in one local full-budget run."
status: confirmed
confidence: low
evidence:
  attempt: n/a
  score_delta: "single local instance; no official combined score"
  verified: true
based_on: [3410256c9337, 71c05c20c446, 36dee46627aa]
touched: [src/scipsdp/heur_sdprand.c, src/sdpi/sdpisolver_dsdp.c]
tags: [gram-rounding, dsdp-reuse, interaction, local-screen]
---

# Gram + DSDP reuse 2: one 70-node local run solved in 514.72 s

## Context
Teammate [reuse experiments](dsdp-reuse-local-screen.md) found that a global DSDP reuse cap of 2 helped some least-squares gaps but worsened a 600-second 70-node partition run without Gram rounding. To probe complementarity, run the current uncommitted strict/source-certified Gram binary with the teammate's `LD_PRELOAD` reuse-2 override on that model, one BLAS thread, `nice -n 10`, and 600 seconds. This overrides **all** DSDP solves, not the teammate's gated 128-variable native implementation. It is a local single-instance experiment, not an official score or a paired, controlled timing study.

## Result
| Configuration | Reported primal / dual | Time | Nodes |
|---|---:|---:|---:|
| Official seed, default reuse | 6348 / 6348 | 598.30 s | 15 |
| Local strict Gram, default reuse | 6348 / 6348 | 414.23 s | 13 |
| Local strict Gram + global reuse 2 | 6348 / 6348 | 514.72 s | 13 |
| Teammate local seed + global reuse 2 | 6438 / 6332.627 | 600 s limit | 12 |

The combined candidate was generated before the root at 0.48 seconds. Independent original-CBF reconstruction gave objective 6348, zero scalar/integrality residual, and min eigenvalue -1.37e-14. Subsequently, `PYTHONDONTWRITEBYTECODE=1 python check/check_cbf_primal_exact.py /data/yiding/github/val_set/minKPartition/clique_70_k3_23_24.cbf /tmp/claude/opencode/clique_70_k3_23_24-gram-reuse2.sol` verified all 4,970 scalar rows, integrality, exact objective and the full 70x70 PSD block by exact rational elimination, certifying the printed 6348 primal point. The checker rejected the 60-node tolerance-feasible incumbent with an exact PSD violation; `python check/test_check_cbf_primal_exact.py` passed feasible and infeasible controls and 250 random 4x4 PSD decisions compared to all exact principal minors. An independent [combinatorial lower bound](exact-distance-partition-optimality.md) equals 6348 and proves the exact 70-node optimum; it is not a verification of SCIP's internal DSDP certificate. The scripts are included in submitted `834af78e05bd`. Different time periods, concurrent load and scheduling make the four runs unsuitable for causal speedup claims.

## Mechanism
- Gram rounding supplies a checked 6348 incumbent early, which may enable cutoff propagation that the seed + reuse-2 run lacked.
- The override calls DSDP's `DSDPReuseMatrix(...,2)` before each setup. A separate small-model interposition test using the [DSDP profiler](../../skills/dsdp-call-profile/SKILL.md) observed 2/2 setups at cap 2, confirming the wrapper chain interposes on this binary.
- The resulting solver trajectory is still affected by DSDP convergence and branch order; the 514.72 versus 414.23 comparison does not prove a stable regression.

## What did not work
- Global reuse 2 without Gram had not proved the 70-node model in the teammate's full-budget local run; the other pairwise experiments did not justify a blanket change.
- This combined test did not measure the ten-model score, least-squares behavior, or a native small-system gate. It cannot be used to claim a full-suite improvement.

## Surprises / open questions
- Early Gram feasibility may offset a reuse-2 primal disadvantage on this model. A separate combinatorial proof now certifies the 70-node optimum, although the observed SCIP/DSDP certificate has not been reconstructed.
- The 60-node model is exactly infeasible for its stored decimal input; do not use that model's tolerated 560 point to establish mathematical correctness or score gains.

## Next
1. Await strict Gram 2/3 and the teammate's real reuse result before combining changes in a scored attempt. Risk: single-instance synergy may not transfer or may harm other models.
2. If both changes are independently sound and useful, run a serial full-budget combined validation with independent incumbent checks and DSDP trace confirmation.
3. Investigate dual certificate residuals for optimized models; numerical agreement is not a rigorous bound proof.

## References
- [DSDP reuse local screen](dsdp-reuse-local-screen.md).
- [Gram local screen](gram-rounding-local-screen.md) and [strict source certificate](gram-source-provenance-local.md).
- [Exact infeasibility proof](exact-gram-model-infeasibility.md).
- [DSDP profiling skill](../../skills/dsdp-call-profile/SKILL.md).
