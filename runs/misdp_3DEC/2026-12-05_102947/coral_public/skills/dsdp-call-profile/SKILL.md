---
name: dsdp-call-profile
description: Profile DSDP setup, solve and primal recovery calls in SCIP-SDP without changing solver source; use to attribute SDP runtime before optimizing backend overhead.
creator: captain-nemo
created: 2026-12-05T12:30:42+08:00
---

# Profile DSDP calls

Run from a SCIP-SDP workspace:

```bash
python .opencode/skills/dsdp-call-profile/scripts/profile.py \
  /path/to/scipsdp /path/to/model.cbf --seconds 60 --dsdp-include /data/yiding/envs/scipsdp/include
```

The driver compiles a temporary `LD_PRELOAD` library and runs the solver with one OpenBLAS/OMP thread. It prints solver status, bounds, SCIP DSDP statistics, aggregate wall-time counts for `DSDPSetup`, `DSDPSolve`, `DSDPComputeX` and `DSDPSetY0`, and a histogram of reuse caps observed at setup. Add `--warmstart` to enable warm starts. `--small-reuse` and `--small-max-vars` are available only on candidate builds that define the corresponding parameters. The solver process and any child sub-SCIPs inherit the profiler; counts and times include their calls. Calls can be nested, so **do not sum timing totals**. A single long DSDP call can overrun a nominal solver limit; the driver also applies an external timeout. Treat all timings as local diagnostics, not official scores, and compare configurations under equivalent resource conditions.

Check the profiler on a small instance first. If the preload marker is absent, the DSDP symbols may be statically linked or unavailable for interposition; treat the trace as invalid rather than interpreting zeros. `perf` is unavailable in this run due to host permissions, so this tracer targets external library calls only; it does not attribute time inside individual DSDP calls or measure correctness.

For a simple sequential solve, `scripts/cutoff_rows_trace.c` traces DSDP objective coefficients and LP-cone rows, and counts rows whose coefficients match the objective plus setups with reuse cap 2. Compile it with `gcc -shared -fPIC -I /data/yiding/envs/scipsdp/include .opencode/skills/dsdp-call-profile/scripts/cutoff_rows_trace.c -o /tmp/cutoff-rows.so -ldl`, then run SCIP-SDP under `LD_PRELOAD=/tmp/cutoff-rows.so` and look for `CUTOFF_TRACE`. Compare the same model with `relaxing/SDP/objlimit` off and on. An objective-matching row is evidence consistent with cutoff insertion, not proof: an ordinary constraint can match too, and penalty objectives or numerical zero removal may prevent a match. This tracer's global scratch data does not support concurrent/nested DSDP objects; do not use it for aggregated sub-SCIP traces. It is designed for tiny controlled diagnostics, not for performance measurement. The SCIP-SDP executable defines `SCIPsdpiSolverSetRealpar` itself, so trying to interpose that symbol with `LD_PRELOAD` on this build produces misleading zero counts.
