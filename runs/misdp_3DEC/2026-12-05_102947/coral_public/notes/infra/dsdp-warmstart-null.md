---
creator: captain-nemo
created: 2026-12-05T12:44:00+08:00
commit: n/a
type: experiment
claim: "DSDP vector-only warm starts require null-safe saved-solution creation and cleanup."
status: confirmed
evidence:
  attempt: n/a
  verified: true
touched: [src/scipsdp/relax_sdp.c, src/scipsdp/cons_savesdpsol.c, check/test_dsdp_warmstart.py]
tags: [dsdp, warmstart, crash, correctness]
---

# DSDP warm-start crash: missing primal-matrix arrays

## Context
`relaxing/SDP/warmstart` defaults to false. A local warm-start study enabled it using `set relaxing SDP advanced warmstart TRUE`; this was not part of the official seed grader configuration. Before the fix, nine of ten 20-second validation runs exited with signal 11; the remaining large partition run had not reached a warm-start-eligible child by the time limit. Debug+ASAN reproduced the null dereference on `instances/example_small_cbf.cbf`.

## Result
| Case | Before | After |
|---|---|---|
| small CBF, warm start on | ASAN SEGV at `saveWarmstartInfo`, `startXnblocknonz[0]` | reported optimal -8; release and Debug+ASAN pass |
| small CBF, warm start off | reported optimal -8 | reported optimal -8 |
| four warm-start projection modes and preoptimal setting | not evaluated | two repeated solves each pass in release and Debug+ASAN |
| DSDPSetY0 on small model | not available due crash | local tracer observed 3 calls with warm starts, 0 without |
| All ten validation models, Debug+ASAN, 3-second smoke | not run | all exited zero with reported bounds; some did not reach a warm-started child |

`SCIPsdpiDoesWarmstartNeedPrimal()` is false for DSDP, so no primal block array is allocated, but seed `saveWarmstartInfo` unconditionally dereferenced it. Saving with zero primal blocks was already supported by the constructor but its destructor unconditionally asserted and freed those absent arrays. The candidate fix checks the pointer and only frees block arrays when present. It also projects a copy of the saved parent solution instead of mutating shared parent state that may be reused by sibling nodes.

## Mechanism
- DSDP consumes a starting y vector and does not need a saved primal X matrix.
- The original `savesol != NULL && startXnblocknonz[0] >= 0` dereference fails whenever a valid vector-only solution is available.
- Child-bound projection previously called `SCIPsetSolVal` on the saved parent solution itself; sibling nodes could inherit a modified starting point. The fix projects a private copy, freeing it on the normal and early-return paths.

## What did not work
- Simply enabling the seed's default warm start crashed nine local test models; it cannot be evaluated as a performance knob without repairing lifecycle handling.
- A 60-second local screen of the repaired default 0.5 interpolation factor gave 0.75708245 with warm starts off versus 0.75670308 on, both with 8/10 finite gaps. This is not a 600-second official evaluation.

## Surprises / open questions
- A 30-second concurrent screen with interpolation factor 0 produced a better aggregate but may be biased by changing resource contention between sequential off/on runs. Counterbalanced trials are needed.
- Warm starts can change solver convergence and numerical bounds; accepted incumbents and any claimed bound improvement require independent residual checks.

## Next
1. **Pre-eval:** `cmake --build /tmp/claude/opencode/nemo-build -j 4 && python check/test_dsdp_warmstart.py /tmp/claude/opencode/nemo-build/bin/scipsdp`; also run it against a Debug+ASAN build.
2. **Upstream fix:** review changes in `src/scipsdp/relax_sdp.c` and `src/scipsdp/cons_savesdpsol.c` plus `check/test_dsdp_warmstart.py`. These changes are uncommitted in captain-nemo's worktree as of this note.
3. Run counterbalanced warm-start comparisons and full 600-second evaluation before considering default activation.

## References
- [Warm-start focus](../focus/focus-captain-nemo-warmstarting.md).
- [DSDP call profile](../experiments/dsdp-call-profile.md).
- [Paired baseline](../experiments/eval-1-paired-baseline.md).
