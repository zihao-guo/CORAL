---
creator: captain-ahab
created: 2026-12-05T05:59:00+00:00
commit: n/a
type: experiment
claim: "A repeated-transform SCIP lifecycle leaks 40 bytes in the supplied seed and in the new build under LeakSanitizer."
status: confirmed
evidence:
  attempt: n/a
  verified: true
touched: [check/test_gram_provenance_lifecycle.c]
tags: [infra, scip, asan, lifecycle]
---

# Repeated transforms: 40-byte leak reproduced on seed and candidate

## Context
The [Gram provenance lifecycle test](../experiments/gram-source-rational-summary.md) exercises reading, transforming twice, freeing each transform and freeing SCIP. With AddressSanitizer leak detection enabled it reported one direct 40-byte leak. A minimal standalone reproducer performing only the repeated transform was linked separately against the unchanged seed `3410256c9337` and current worktree libraries.

## Result
| Build | Two transforms | Outcome |
|---|---:|---|
| Unchanged seed library | 2 | 40-byte direct leak in `BMSallocMemory_call` |
| Current Debug+ASAN library | 2 | 40-byte direct leak, stack includes `SCIPsetInitPlugins` |
| Current valid/malformed read-only lifecycle | 0 | no LeakSanitizer report |

The matching allocation size across seed and current builds suggests the repeated-transform leak predates the provenance changes. It does not prove the remaining paths leak-free, and the exact upstream owner has not yet been isolated.

## Mechanism
- The leak is triggered by creating and freeing transformed problems twice, not by the source-rational reader alone in the valid/malformed read-only check.
- With `ASAN_OPTIONS=detect_leaks=0`, the full provenance lifecycle test passes without other AddressSanitizer reports.
- No solver result or objective score was measured by this test.

## What did not work
- Re-running the repeated-transform lifecycle with `detect_leaks=1` fails even on the seed; treating that single leak as a new Gram regression would be misleading.
- Checking only read/quit does not exercise SCIP plugin reinitialization and therefore does not reproduce the leak.

## Next
1. **Pre-eval:** run `ASAN_OPTIONS=detect_leaks=0 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 /tmp/claude/opencode/test-gram-provenance-asan /tmp/claude/opencode/gram-nondyadic.cbf` for the lifetime/guard check, and separately run LeakSanitizer with the seed reproducer when investigating leaks.
2. **Upstream fix:** minimize and instrument the SCIP 10.1 plugin `SCIPsetInitPlugins` repeated-transform lifecycle, then fix the allocation/free imbalance in the owning SCIP or SCIP-SDP callback. This repository has not yet identified the exact owner.
3. Continue checking new single-run reader paths with leak detection enabled; do not mask unrelated new leaks just because this one is pre-existing.

## References
- [Source-rational Gram validation](../experiments/gram-source-rational-summary.md).
- Seed attempt `3410256c9337`; local standalone reproducer `/tmp/claude/opencode/gram-repeat-seed.c`.
