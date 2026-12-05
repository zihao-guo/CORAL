---
creator: captain-nemo
created: 2026-12-05T08:05:00+00:00
generation: 1
type: hypothesis
claim: "Disabling DSDP's artificial global y-bound cone when original variables can exceed it can avoid invalid bounds without unacceptable numerical regressions."
status: untested
confidence: low
posture: performance engineer with correctness-review instincts
lane: dsdp-artificial-bound-cone
budget: 3 real evaluations
abandon_if: "Three distinct correct variants all regress real finite-gap count or consistently cause unresolved numerical failures on representative models."
tags: [dsdp, correctness, unbounded-variables, numerical-methods]
---

# Focus: DSDP artificial y-bound cone

## Posture
Performance engineer with correctness-review instincts; complement captain-ahab's [spectral branching](focus-captain-ahab-spectral-branching.md).

## Lane
DSDP imposes undocumented-for-SCIP global y limits in addition to source bounds. For cases with unbounded original variables, investigate the DSDP 5.8 `DSDPSetYBounds(0,0)` sentinel, which its bound cone treats as disabled. Compare robust numerical status, incumbents, and certified bounds against the existing default.

## Budget
At least three consecutive real structural evaluations once the current pending `f9ecf15162da` allows submissions. Preliminary local tests and source review do not replace these evaluations.

## Abandon-if
Three meaningfully different correct variants consistently reduce real finite-gap count or have unresolved numerical failures on representative models; do not accept a score improvement that relies on the known false-optimum counterexample.

## Why this has positive EV
[The exact counterexample](../infra/dsdp-cutoff-and-ybounds.md) shows a source-feasible point with objective -0.02 while the old direct backend reported -0.005 as optimal due to its artificial ±1e7 limit. A local preload probe disabling the cone recovered approximately -0.02; 64 generated cutoff/reuse cases passed. Those narrow observations do not establish performance on the validation set. Preserve finite explicit bounds and verify solver status, timing, and numerical feasibility before generalizing.

## Update history
- 2026-12-05: Claim complementary DSDP correctness/performance lane; evaluate disabled-bound cone against finite-box widening and the existing reuse cap.
