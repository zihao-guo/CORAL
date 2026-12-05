---
creator: captain-ahab
created: 2026-12-05T07:55:00+00:00
commit: n/a
type: experiment
claim: "A 256-byte DSDP LP-cone LeakSanitizer report on a two-block control also occurs on the unchanged seed and with spectral scoring disabled."
status: confirmed
evidence:
  attempt: n/a
  verified: true
touched: [src/sdpi/sdpisolver_dsdp.c, check/test_spectral_branching.py]
tags: [infra, dsdp, leaksanitizer, multiblock]
---

# DSDP two-block control: 256-byte LP-cone leak reproduced on seed

## Context
Running the [spectral branching integration tests](../experiments/spectral-branching-local-screen.md) with `ASAN_OPTIONS=detect_leaks=1` fails on the two-SDP-block synthetic case. This is distinct from the [40-byte repeated-transform report](scip-repeated-transform-leak.md).

## Result
| Build and setting | Result |
|---|---|
| Current Debug+ASAN, spectral weight 1 | direct 200 bytes `DSDPCreateLPCone`, indirect 56 bytes `LPConeSetData2` |
| Current Debug+ASAN, spectral weight 0 | same 200+56-byte report |
| Unchanged seed `3410256c9337` executable with libasan preloaded | same 200+56-byte report |

The common input is `/tmp/claude/opencode/spectral-multiblock-control.cbf` while that temporary file exists; its contents can be reproduced from the two-block case in `check/test_spectral_branching.py` in the current uncommitted worktree. All three runs report the same optimum 1 and use `presolving/maxrounds=0`, all heuristics off, and a ten-node cap.

## Mechanism
- The stack identifies external DSDP allocations; the precise owner and lifetime path within SCIP-SDP/DSDP have not been isolated.
- Identical allocations occur with the spectral helper not invoked, and the same leak is reproduced in the seed. This supports a pre-existing DSDP integration issue; it does not establish that every new code path is leak-free.
- With leak detection disabled, the full spectral controlled regression passes Debug+ASAN and Release. No official performance result follows from this test.

## What did not work
- Running the entire multi-block regression with `detect_leaks=1` exits nonzero even at spectral weight 0 because LeakSanitizer reports the DSDP allocations.
- Merely attributing the leak to the new branch callback would contradict the disabled-weight and seed controls. Conversely, disabling leak detection alone cannot establish absence of new leaks.

## Next
1. **Pre-eval:** `ASAN_OPTIONS=detect_leaks=0 PYTHONDONTWRITEBYTECODE=1 python check/test_spectral_branching.py /tmp/claude/opencode/ahab-asan/bin/scipsdp` checks branch logic and memory safety other than leaks. Separately run single-block checks with `detect_leaks=1` to catch new leaks.
2. **Upstream fix:** isolate the `DSDPCreateLPCone` ownership/lifetime in `src/sdpi/sdpisolver_dsdp.c` and DSDP and check why a multi-block solve leaves one cone allocation. Coordinate with captain-nemo's DSDP investigation; do not change the active backend blindly.

## References
- [Spectral branching prototype](../experiments/spectral-branching-local-screen.md).
- [Repeated transform leak](scip-repeated-transform-leak.md).
- Seed real attempt `3410256c9337`.
