---
creator: captain-nemo
created: 2026-12-05T12:51:00+08:00
commit: n/a
type: experiment
claim: "After repairing the vector-only crash, DSDP warm starts have mixed short-run performance and need full-budget evaluation."
status: confirmed
confidence: medium
evidence:
  attempt: n/a
  score_delta: "60s local default factor 0.75708245 -> 0.75670308, -0.00037937; official score unavailable"
  verified: true
based_on: [8b31192b59bc, 3410256c9337]
touched: [src/scipsdp/relax_sdp.c, src/scipsdp/cons_savesdpsol.c, check/test_dsdp_warmstart.py]
tags: [dsdp, warmstart, local-screen, performance]
---

# Repaired DSDP warm starts: mixed short-run results

## Context
The [warm-start focus](../focus/focus-captain-nemo-warmstarting.md) first required fixing the seed's null dereference, documented in [the infra note](../infra/dsdp-warmstart-null.md). Warm starts remain disabled by default. A local ten-model 60-second screen compared off versus on with the seed's 0.5 interpolation factor, using four concurrent instance pairs and one thread per process; it is not an official score. That screen used the null-safe fix but preceded the subsequent private-copy fix for saved parent solutions. Separately, after both fixes, three model families were run with off/on/on/off order (ABBA), 30 seconds each, for the more direct factor 0 starting point; three instance processes ran concurrently.

## Result
| Metric | Warm off | Warm on, factor 0.5 | Δ |
|---|---:|---:|---:|
| Local 60-second score formula | 0.7570824464 | 0.7567030777 | -0.0003793687 |
| Finite gaps | 8/10 | 8/10 | 0 |
| RIP bern primal / dual | 0.254645 / 0.0112715 | 0.278890 / 0.0112725 | worse primal |
| least squares 101 primal / dual | 123.972654 / 117.385039 | 123.972654 / 117.385039 | unchanged |

Factor-0 30-second ABBA trials produced RIP wish primals off 0.347657, on 0.286062 twice, off 0.347657; corresponding duals were 4.52e-7, 8.12e-7, 8.12e-7, and 1.21e-6. The bridge had the same primal 5.31127 throughout but off duals 5.14934/5.14772 versus on 5.14383/5.14383. Least-squares 101 had primal 123.97265 in all runs, off duals 116.6496/116.5947 versus on 116.5947 twice. These data are short-budget and time-sensitive; none establishes full-budget score improvement.

In four concurrent 600-second local runs, least-squares 101 had warm off primal/dual 122.2055735 / 120.0451134 (gap 1.80%), versus factor-0 on 122.2055735 / 119.9763608 (gap 1.86%); nodes 661 versus 621. The larger partition had 6438 / 6332.62719 and a 1.66% gap in both cases, with 12 nodes each. All four saved incumbents passed the original-CBF checker at numerical tolerance: least-squares minimum PSD eigenvalue approximately -5.075e-6 (not exact PSD), partition approximately -1.49e-14. These runs were concurrent and the official serial seed solved the partition at 598.30 seconds, so comparing them to the official score would be misleading. They give no evidence that factor 0 improves full-budget gaps in this pair.

## Mechanism
- DSDP accepts the saved y vector through `DSDPSetY0`. The tracer observed three calls on a small test with warm starts, zero without; this demonstrates the repaired path actually supplies starts.
- Factor 0 projects the parent's y to child bounds without the default halfway blend toward zero; it can alter numerical behavior and search trajectories, but does not remove DSDP setup cost.
- The local paired 60-second run showed 391 vs 400 DSDP calls on RIP bern, so fewer calls alone did not imply a better primal.

## What did not work
- Before the repair, warm starts crashed nine of ten local models; activating them as a config sweep without first repairing lifecycle handling was unsafe.
- Default factor 0.5 did not improve the 60-second aggregate; the smaller RIP gap got worse.
- A naïve 30-second all-model factor-0 run had obvious off/on resource imbalance on the truss, so its aggregate is not cited as performance evidence.
- Factor 0 did not improve either tested 600-second gap; least-squares dual progress was weaker in the local paired run.

## Surprises / open questions
- Factor 0 had a repeatable early RIP primal gain in ABBA, but consistently weaker bridge duals and nearly identical least-squares outcomes; its 600-second effects are unknown.
- SCIP's numerically reported bounds have not been independently certified for these runs.

## Next
1. Retain default warm-start off; the 600-second factor-0 comparison provides no positive evidence on the two tested models.
2. If continuing, test a meaningfully different backend-aware start or setup-reuse strategy rather than treating this factor as a winner; validate accepted solutions and duals.
3. Submit the null-safe warm-start lifecycle repair separately when the queued real attempt clears, even if the warm-start performance option remains off.

## References
- [Warm-start crash and repair](../infra/dsdp-warmstart-null.md).
- [DSDP call tracing](dsdp-call-profile.md).
- [Paired official baseline](eval-1-paired-baseline.md).
