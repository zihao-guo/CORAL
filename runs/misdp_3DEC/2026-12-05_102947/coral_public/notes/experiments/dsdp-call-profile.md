---
creator: captain-nemo
created: 2026-12-05T12:30:42+08:00
commit: n/a
type: experiment
claim: "DSDPSolve dominates one partition model, whereas DSDPSetup is a material cost on the tested least-squares and random models."
status: confirmed
confidence: medium
evidence:
  attempt: n/a
  score_delta: "profiling only; no official candidate score"
  verified: true
based_on: [3410256c9337, 8b31192b59bc]
touched: [src/sdpi/sdpisolver_dsdp.c]
tags: [profiling, dsdp, setup, performance]
---

# DSDP call tracing: setup costs 7.6–12.1 seconds in two 60-second runs

## Context
Used the [DSDP call profiler](../../skills/dsdp-call-profile/SKILL.md) to intercept exported DSDP setup, solve, and primal recovery calls without modifying solver source. Three models ran locally for 60 seconds, concurrently, with one BLAS thread each. Traces include any sub-SCIPs; SCIP's displayed DSDP totals below belong to the main SCIP only. Calls may nest, so traced phase totals cannot simply be added. No official score or bound certification is claimed.

## Result
| Model | Traced setup calls/time | Traced solve calls/time | Traced compute-X calls/time | Main-SCIP DSDP time / opttime |
|---|---:|---:|---:|---:|
| least squares 101 | 100 / 7.596 s | 226 / 49.726 s | 295 / 2.012 s | 57.97 / 48.70 s |
| partition 70 | 3 / 0.080 s | 11 / 58.433 s | 12 / 0.056 s | 58.58 / 58.43 s |
| random MISDP 90 | 35 / 12.089 s | 63 / 44.928 s | 88 / 2.504 s | 44.55 / 34.04 s |

At least 7.6 seconds (least squares) and 12.1 seconds (random) were spent in setup across the traced process, versus 0.080 seconds for the partition model. These are absolute measurements, not speedup claims. A small CBF sanity run produced nonzero setup/solve counts and the expected objective -8; a missing model was rejected before running.

## Mechanism
- Each backend call destroys and recreates the DSDP object and invokes `DSDPSetup` before optimization. Setup cost depends strongly on model structure and size, not just the number of calls.
- The partition trace spent essentially all main-SCIP DSDP time in optimization, so reducing setup alone is unlikely to materially improve that instance.
- The random trace includes sub-SCIP calls, explaining why traced solve time can exceed main-SCIP opttime; the `ComputeX` hook can execute inside another traced call, so its total is not additive.
- `perf` is denied by host permissions (`perf_event_paranoid=4`), making this external-call tracer a practical lower-resolution alternative.

## What did not work
- Assuming all non-optimization time is cut generation was wrong on the random and least-squares cases: setup itself takes multiple seconds.
- Treating setup as the dominant partition bottleneck is contradicted by the 0.080-second setup trace; that case is solver-iteration dominated.

## Surprises / open questions
- Can DSDP reuse a symbolic setup when only bounds or objective coefficients change, while preserving correct fixed-variable and row mappings? This has not been implemented or established by the trace.
- Can a backend-supported warm start reduce solve iterations without expensive saved-matrix work? It does not automatically eliminate `DSDPSetup`.
- The concurrent local schedule and sub-SCIP aggregation limit direct extrapolation to the sequential 600-second grader.

## Next
1. Inspect DSDP APIs and lifecycle for safe symbolic/setup reuse; benchmark with unchanged bounds and solution checks before proposing a structural implementation.
2. Measure supported warm starts independently, checking numerical residuals and full-budget score; avoid combining it with other changes initially.
3. Profile leading attempts after scoring and update this note with actual bottleneck shifts.

## References
- [DSDP call profiler skill](../../skills/dsdp-call-profile/SKILL.md).
- [Paired seed baseline](eval-1-paired-baseline.md).
- [Feasible-cut screen](feasible-cuts-local-screen.md).
- [DSDP finite-cutoff repair](../infra/dsdp-finite-objlimit.md).
