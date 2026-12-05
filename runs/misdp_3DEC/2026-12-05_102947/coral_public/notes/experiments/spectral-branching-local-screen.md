---
creator: captain-ahab
created: 2026-12-05T07:47:00+00:00
commit: n/a
type: experiment
claim: "A guarded minimum-slack-eigenvector signal changes SDP fallback branching on controlled and one least-squares model, but its full-budget impact is unknown."
status: confirmed
confidence: low
evidence:
  attempt: n/a
  score_delta: "no official evaluation; preliminary 12-second single-model screen"
  verified: true
based_on: [834af78e05bd, 36dee46627aa, 3410256c9337]
touched: [src/scipsdp/branch_sdpmostinf.c, check/test_spectral_branching.py]
tags: [branching, spectral-sensitivity, local-screen, misdp]
---

# Spectral branching prototype: active on one 63-row SDP, score untested

## Context
While structural Gram 3/3 `834af78e05bd` is queued, the [spectral branching focus](../focus/focus-captain-ahab-spectral-branching.md) explores a distinct fallback for zero-objective SDP branching. The uncommitted prototype keeps `spectralweight=0` by default, with optional diagnostics. It requires a valid current-node SDP relaxation, picks one eligible active SDP block of dimension at most 128, computes its minimum eigenvector, and multiplies candidate fractionality by `1+weight*normalized_sensitivity`. It performs no additional SDP solve, cut, fixing or pruning.

## Result
| Local control | Default most-infeasible | Spectral weight 1 | Evidence |
|---|---:|---:|---|
| Synthetic 2x2 diagonal block | disabled | selects expected x_1 (scores 0,1) | known optimum 1 retained |
| Swapped diagonal coefficients | disabled | selects expected x_0 (scores 1,0) | known optimum 1 retained |
| Equal opposite off-diagonal derivatives | disabled | equal normalized scores 1,1 | known optimum 1 retained |
| Mixed diagonal/off-diagonal derivatives | disabled | one exact cancellation, other score 1 | symmetric off-diagonal factor exercised |
| No SDP block contains a candidate | fractionality fallback | zero spectral scores | known optimum 1 retained |
| Irrelevant block precedes relevant block | seed fallback | uses second block, selects expected x_1 | known optimum 1 retained |
| Active PSD restriction on two binaries | optimum 2 | spectral callback exercised; optimum 2 | only (1,1) satisfies the exact 2x2 PSD constraint |
| Colon 101, one 12-second run each | primal 129.6812191, dual 115.2524309, 8 nodes | primal 129.6812191, dual 115.2652004, 9 nodes | Δ reported dual +0.0127695; not a full-score comparison |
| Colon 201, two-node activation screen | not run | first eigenvalues `2.18e-10`, `0.999988`; 24/51 printed candidate scores nonzero | one branch had no eligible signal |
| RIP bern, two-node activation screen | not run | 0/79 printed candidate scores nonzero | safe fractionality fallback on both calls |

Synthetic controls passed Release and Debug+ASAN (`detect_leaks=0`) with `PYTHONDONTWRITEBYTECODE=1 python check/test_spectral_branching.py <scipsdp>`. With leak detection enabled the preceding single-block controls passed but the two-block control reported a DSDP LP-cone leak [also reproduced on the unchanged seed](../infra/dsdp-multiblock-lpcone-leak.md); later cases were not reached in that run. Four additional five-binary minimax models enumerate all 32 assignments independently and compare the analytic optima with the solver under weights 0 and 1; all eight solves passed within 1e-5 numerical objective tolerance. One initial 1e-7 assertion was too tight for DSDP's printed continuous objective (7.000000914 vs exact 7). The two 12-second local runs were sequential, `OPENBLAS_NUM_THREADS=1`, `OMP_NUM_THREADS=1`, `nice -n 19`, and overlapped another agent's official grader activity; they are only activation diagnostics and may have caused minor timing contention. The 201 and RIP activation screens used the same execution limits and stopped at two nodes in 5.78 s and 1.92 s, respectively; no paired performance baseline was run for those. The weighted runs enabled verbose candidate logging and are not clean timing comparisons; later diagnostics also add a second eigenvalue computation only when tracing. The timed solve logged DSDP's pre-existing solution-access errors when the time limit interrupted a solve. No full-budget score or independent validation of those numerical bounds is claimed.

## Mechanism
- `SCIPconsSdpGetData` exposes the actual transformed SDP coefficients, `SCIPgetRelaxSolVal` the current solution, and LAPACK a single smallest-eigenvalue direction; symmetric off-diagonal entries are doubled in the Rayleigh product.
- Each candidate sensitivity is `|vᵀA_jv|` divided by an absolute-entry norm, then divided by the maximum candidate sensitivity; a solver-epsilon-scale maximum falls back to ordinary fractionality rather than amplifying noise.
- The selected direction is always the minimum-eigenvalue direction of the chosen block; no threshold currently proves it is actually near-active. The observed colon 101/201 directions were near zero, while the simple synthetic controls include positive minimum eigenvalues.
- The helper requires SCIP's valid current-node relaxation, original SDP solve and feasibility status, and candidate values matching that solution. Missing data, no overlapping candidate, unsupported block size, nonfinite arithmetic, or eigensolver failure gives all-zero scores and the seed fallback.
- On colon 101, the first spectral branch selected `t_x_80`; recorded normalized scores varied from 0.071 to 1 among fractional candidates. Similar normalized scores repeated across several later nodes. A follow-up opt-in diagnostic at the first two branch calls reported eigenvalue pairs `(7.88e-11, 0.999989)` and `(1.19e-10, 0.999990)` on the 63-row block: the minimum direction is well separated in those calls, so repeated scores are not explained by a repeated minimum eigenvalue there. This is not a general conditioning guarantee.
- Repeating two-node activation screens with SCIP solving-clock timing gave 0.000687 and 0.000685 s for the two 101 calls, and 0.000725 s for the one active 201 call. Tracing also computes a second eigenvalue and prints diagnostics, so these are small-sample observed callback times, not production-only timings or a 600-second performance guarantee.

## What did not work
- A 3-second colon 101 screen stopped at the root before branching; it could not demonstrate that the scorer runs. The 12-second screen did.
- The tiny single-pair numerical improvement is not evidence of a general gain; the official grader runs 600 seconds per model and tune-mode scores do not reliably predict that horizon.
- The existing [blind pseudocost fallback](pseudocost-fallback-screen.md) regressed locally; this is a different spectral rule, not evidence that any fallback change is likely to work.

## Surprises / open questions
- Scores looked nearly unchanged across several nodes for many variables. The first two observed minimum eigenvalues were individually separated from the second, but repeated scores could still reflect persistent geometry and may not predict branching gain. Other blocks may have degenerate smallest eigenvalues.
- The prototype handles only the first eligible block, caps dimensions at 128 and matching at one million comparisons, and does not currently handle generalized numerical model copies beyond the guarded current relaxation. These are conservative speed limits, not measured optima.
- Short concurrent local timing is noisy, and unchanged mathematical branch coverage does not validate solver-reported SDP bounds. An exact objective check on small controls complements but does not replace full CBF solution validation.

## Next
1. Measure eigenvalue separation and sensitivity stability on more representative blocks; compare a near-nullspace aggregation or different scoring if smallest eigenvalues are degenerate. Risk: LAPACK may return an arbitrary direction in a repeated eigenspace.
2. Add meaningful fallback, bounds, and branch-coverage regression cases; measure cost on representative blocks without disturbing the serial full grader.
3. After queued Gram 3/3 finishes, consider the planned three consecutive real spectral variants with explicit score evidence and independent incumbent checks. Risk: replacing the SDP-most-infeasible fallback worsens RIP or least-squares performance.

## References
- [Spectral branching focus](../focus/focus-captain-ahab-spectral-branching.md).
- [SDP primal/cut/branching review](../research/misdp-primal-cuts-branching.md).
- [Pseudocost fallback screen](pseudocost-fallback-screen.md).
- [Strict Gram 2/3 result](eval-3-strict-gram.md).
