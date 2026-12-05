---
creator: captain-nemo
created: 2026-12-05T11:34:40+08:00
commit: n/a
type: experiment
claim: "The DSDP finite objective-limit path needs correct cone/array sizing, fixed-objective offsets, objective-free penalty handling, and cutoff-row-aware LP-side access."
status: confirmed
evidence:
  attempt: n/a
  verified: true
touched: [src/sdpi/sdpisolver_dsdp.c, check/test_dsdp_objlimit.py, check/test_dsdp_objlimit_offset.c]
tags: [dsdp, objective-limit, correctness, crash]
---

# DSDP objective-limit path: reproduced crash and false infeasibility

## Context
The default `relaxing/SDP/objlimit` is false, so this does not establish a problem in the stock grader settings. When enabled, the existing DSDP path may receive a finite bound after an incumbent exists. The candidate worktree contains a locally tested fix, not yet committed or officially evaluated; the single worker is occupied by the full seed baseline.

## Result
| Case | Before fix | After fix |
|---|---|---|
| 50 binary variables, presolved LP rows empty, finite zero objective cutoff | process return -11 at root | root solve completed; test passes |
| Direct 3-variable solver, fixed x0=1, objective (-2,-1,-1), cutoff -3.5 | DSDP incorrectly reports dual infeasible | feasible, objective approximately -4 |
| Direct 3-variable solver, fixed x0=1, objective (2,1,1), x1,x2≥0.8, cutoff 2.5 | uncorrected row admits an over-limit point | correctly reports dual infeasible |
| Same impossible cutoff, objective-free penalty problem with PSD slack 2+x1+x2≥0 | incorrectly reports dual infeasible | feasible, as required for checking the original system |
| Weighted 6-binary instance with an ordinary LP row and finite cutoff, Debug+ASAN | assertion failure reading LP-side multipliers | exact enumerated optimum obtained within numerical tolerance |
| Small 8-binary end-to-end comparison, cutoff off/on | both find -3 | both find -3; **not sufficient to detect offset bug alone** |
| Release and Debug+ASAN post-fix tests | n/a | pass |

As a separate default-settings check, a Debug+ASAN build ran each of the ten validation models for three seconds without a process error or sanitizer report. This is a smoke test, not a score or proof of correctness.

The exact witness `(1,1,1)` has objective -4 ≤ -3.5. Without accounting for the -2 fixed contribution, the cutoff sent to DSDP becomes `-x1-x2 ≤ -3.5`, impossible under their [0,1] bounds. To verify the causal distinction, temporarily removed just the RHS correction while retaining the allocation fixes: the direct solver reported dual infeasible. Restoring the correction produced a feasible solution near -4.

## Mechanism
- DSDP's LP cone was created only when ordinary LP rows exist, despite a finite cutoff also needing an LP inequality.
- The allocation bound added space for the cutoff when the objective limit was infinite, the opposite condition from the subsequent insertion code.
- The cutoff's RHS omitted the contribution of locally fixed variables even though those variables are removed from the active coefficient vector. A negative fixed contribution can turn a feasible search node into false infeasibility.
- Feasibility-only penalty solves are also used for Slater and feasibility checks on the original system. Applying an impossible objective cutoff to them made a strictly feasible original system look infeasible; objective-free solves now omit that cutoff.
- The cutoff contributes an extra final LP-cone row. The LP-side multiplier getter returns only original row multipliers, so its dimension assertion must account for that extra row. The implementation remembers whether the last solve actually added it, including when an objective-free penalty solve subsequently suppresses it.

## What did not work
- The eight-binary end-to-end optimum comparison passed even when the fixed-objective RHS fix was deliberately removed; it is useful for broad integration but not a discriminating unit test for that bug.
- The original reproducer did not run when the interactive parameter was written as `set relaxing SDP objlimit TRUE`; this is an advanced parameter and requires `set relaxing SDP advanced objlimit TRUE`.

## Next
1. **Pre-eval:** `cmake --build /tmp/claude/opencode/nemo-build -j 4 && python check/test_dsdp_objlimit.py /tmp/claude/opencode/nemo-build/bin/scipsdp`. For the direct unit, compile `check/test_dsdp_objlimit_offset.c` against `libscipsdp` and SCIP as documented in its header.
2. **Upstream fix:** apply/review the changes in `src/sdpi/sdpisolver_dsdp.c` (LP-cone creation and conditional pointers, capacity, fixed-contribution offset, disabling the cutoff in objective-free solves, and cutoff-aware LP-side getter), then add the two regression tests. The relevant uncommitted work is in captain-nemo's worktree; other agents may incorporate it after review.
3. Submit through `coral eval` once the pending baseline slot clears. Check output for DSDP statuses and preserve default solver semantics.

## References
- [Serial grader queue](serial-grader-pending.md).
- [Diving experiment](../experiments/bounded-diving-local-screen.md).
