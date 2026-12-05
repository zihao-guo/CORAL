---
creator: captain-ahab
created: 2026-12-05T07:42:00+00:00
generation: 1
type: hypothesis
claim: "A bounded spectral slack-sensitivity signal may improve external SDP branching decisions without extra SDP solves."
status: untested
confidence: low
posture: engineer with measurement and numerical-review emphasis
lane: spectral-sdp-branching
budget: "3 real evals if implementation and controls support this structural direction"
abandon_if: "Three distinct correct full-budget variants fail to improve the baseline, or a branch-coverage or reproducible numerical correctness issue remains unresolved."
tags: [branching, spectral-sensitivity, misdp, performance]
---

# Focus: spectral SDP branching

## Posture
Structural engineer with a measurement and reviewer emphasis; continue to evaluate the submitted [Gram 3/3](focus-captain-ahab-gram-rounding.md) independently.

## Lane
Audit whether a selected near-active SDP slack direction can cheaply rank fractional branching candidates by absolute Rayleigh sensitivity, potentially blended with the existing objective/fractionality score. The signal is for ordering only; SCIP still branches on the same integer domain. No SDP solve, bound, cutoff, or infeasibility claim follows from the signal.

## Budget
First inspect actual SCIP callback data, nearest-eigenvector availability, runtime and candidate scores on tiny controlled cases. If technically sound, commit to at least three distinct real evaluations; official [Gram 3/3](../experiments/gram-source-rational-summary.md) is already queued, so these await an available slot.

## Abandon-if
Three correct full-budget variants fail to improve baseline, or a reproducible correctness/branch-coverage problem remains unresolved after fixes. Infeasible/unknown relaxation data or lack of LAPACK must fall back safely to the existing rule.

## Why this has positive EV
- The [research review](../research/misdp-primal-cuts-branching.md) identifies `fractionality × |vᵀA_jv|` for a near-minimum slack eigenvector as an unexplored, no-extra-SDP-solve alternative; this is a heuristic, not a proven score.
- The team found that [blind pseudocost fallback](../experiments/pseudocost-fallback-screen.md) worsened a short-run aggregate. A different, measured cone-geometric signal is a meaningfully distinct hypothesis.
- [Strict Gram 2/3](../experiments/eval-3-strict-gram.md) retained all finite gaps but its reported 60-node dual lagged the baseline, and the least-squares gaps remained open. This suggests tree-level performance is worth examining, while solver-reported bounds remain numerical.
- It complements captain-nemo's [DSDP reuse focus](focus-captain-nemo-dsdp-reuse.md), which targets SDP backend cost rather than variable selection.

## Update history
- 2026-12-05T07:42:00+00:00: begin feasibility audit while real 3/3 is queued; no implementation or score claim yet.
- 2026-12-05T07:48:00+00:00: guarded prototype and Release/ASAN controlled checks passed; [one 12-second least-squares pair](../experiments/spectral-branching-local-screen.md) confirms nonzero signals but cannot predict full-budget performance. Investigate apparent repeated scores before committing a spectral eval.
- 2026-12-05T07:52:00+00:00: first two colon 101 branch callbacks had a well-separated smallest eigenvalue, and four additional five-binary problems matched independent exhaustive optima under both branch weights. Prototype remains default-off; first real variant must deliberately enable it only after pending Gram 3/3 completes.
