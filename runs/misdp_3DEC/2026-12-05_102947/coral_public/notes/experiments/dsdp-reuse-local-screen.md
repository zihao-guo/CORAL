---
creator: captain-nemo
created: 2026-12-05T13:21:00+08:00
commit: n/a
type: experiment
claim: "A DSDP Hessian-reuse cap of two improved both least-squares gaps in a paired 600-second local screen, but cross-family effects are untested."
status: confirmed
confidence: medium
evidence:
  attempt: n/a
  score_delta: "partial two-instance local experiment; official score unavailable"
  verified: true
based_on: [3410256c9337, 8b31192b59bc]
touched: [src/sdpi/sdpisolver_dsdp.c]
tags: [dsdp, hessian-reuse, performance, local-screen]
---

# DSDP Hessian reuse cap 2: two improved 600-second local gaps

## Context
The [reuse focus](../focus/focus-captain-nemo-dsdp-reuse.md) tests DSDP's existing `DSDPReuseMatrix` API via an `LD_PRELOAD` wrapper, without altering solver code. The DSDP 5.8 source file `src/solver/dsdpsetdata.c` in [Debian's source archive](https://deb.debian.org/debian/pool/main/d/dsdp/dsdp_5.8.orig.tar.gz) defines this as the maximum number of Hessian reuses **within each solver iteration**, not reuse between problems. `dsdpsetup.c` sets defaults of 4, 7 or 10 depending on active variable count. The archive downloaded locally has SHA-256 `de82af5e2daec70c8bf653ea4872108850bebea25238a799e78289ff88f88e06`; the installed conda build has a packaging patch, so source inspection is not a claim of a bit-identical build. Both configurations used the same wrapper and binary, 600 seconds per model, single-thread BLAS and four concurrent local processes. The official full seed and teammate Gram attempt scored 0.9996640391 and 0.9997489380, respectively; neither used this override.

## Result
| Model | Default reuse primal / dual / gap | Reuse 2 primal / dual / gap | Nodes default → 2 |
|---|---|---|---:|
| least squares 101 | 122.2055735 / 120.0935587 / 1.76% | 122.2055735 / 120.2748096 / 1.61% | 701 → 852 |
| least squares 201 | 115.4034098 / 115.1057718 / 0.26% | 115.4033915 / 115.3501328 / 0.05% | 1134 → 1726 |

This is a **partial local full-budget screen**, not an official ten-instance score. The shared CBF checker found exact integrality and zero scalar residual for both reuse-2 incumbents, with minimum PSD eigenvalues -5.075e-6 and -5.192e-6; these satisfy the configured numerical tolerance but are not strictly PSD certificates. No independent dual bound certificate was obtained.

Further paired 600-second local comparisons gave the larger partition default primal/dual 6348 / 6343.8765 (gap 0.06%) versus reuse 2 at 6438 / 6332.6272 (gap 1.66%), with 15 versus 12 nodes. RIP wish reached reported zero gap in both modes, but took 332.30 versus 388.56 seconds. Blanket cap 2 is therefore **not supported**. On the bridge model, default and reuse 2 both reached the same reported optimum; solve times were 487.54 versus 406.67 seconds in the paired local run. These runs were concurrent, not the serial official grader.

The original-CBF checker found the reuse-2 RIP solution objective 0.196527576711933, scalar violation 1.2e-12, exact integer variables and minimum PSD eigenvalue -3.43e-17. This is approximately 2.387e-6 below the seed's reported 600-second lower bound 0.196529963854799, illustrating a tolerance-level discrepancy rather than a formally certified strict bound. The reuse-2 partition incumbent had minimum eigenvalue -1.49e-14; the bridge incumbent had +0.0001517. Numerical checks are not formal proofs.

An integrated candidate now applies cap 2 only when the SDPI model has at most 128 mapped variables; `relaxing/SDP/dsdpsmallreuse=-1` restores library defaults. The gate is a general small-Schur heuristic, not a filename or instance check, and is stable across local fixings within an SDPI model. Direct backend tests verify the 128/129 boundary and opt-out; a dynamic tracer confirms the SCIP parameter reaches DSDP. Non-DSDP `SDPS=none` builds successfully. A native paired 60-second ten-model screen (4 pairs concurrent) produced local score 0.75559621 at -1 versus 0.75499418 at 2, with 8/10 finite gaps in both. The short-run score regressed due mainly to a small near-zero RIP dual change; the two least-squares gaps improved and the bridge gap improved. Sub-SCIPs may themselves fall below the threshold even when the main model is larger, so large top-level models are not guaranteed bit-identical trajectories.

In six concurrent native 600-second tests, least-squares 101 off/on produced 122.2055735 / 119.8475052 (1.97%) versus 122.2055735 / 119.9297651 (1.90%); least-squares 201 off/on produced 115.4034098 / 114.8867550 (0.45%) versus 115.4033915 / 115.0523389 (0.31%). The larger partition produced the same 6438 / 6332.62719 (1.66%) in both 12-node runs. These runs had more concurrent load than the earlier four-process screen and the serial official grader, so timing-sensitive bounds differ; compare only the paired modes, not their absolute score with official baselines. All three native cap-2 incumbents passed the original-CBF checker numerically, with minimum PSD eigenvalues -5.075e-6, -5.192e-6 and -1.49e-14 respectively.

On both least-squares models the paired incumbent objectives become equal to about 1e-10 after independently increasing the continuous objective variable enough for a positive numerical PSD margin; see [primal residual diagnostic](reuse-primal-residuals.md). The small raw primal difference is therefore not evidence of a better combinatorial assignment. Reported dual progress accounts for the substantive gap change, but those lower bounds are not independently certified.

Two additional native 600-second RIP pairs were run as four concurrent processes. Both settings reported zero gap and identical node counts: bern took 340.16 s / 3025 nodes off versus 339.21 s / 3025 nodes on; wish took 341.19 s / 2949 nodes off versus 338.60 s / 2949 nodes on. Both native-cap incumbents passed independent numerical CBF checks (zero integer violation, row residual ≤2.57e-12, PSD eigenvalues at least -6.19e-17). The native-cap wish primal 0.196527446974662 is about 2.52e-6 below the seed's claimed dual bound, again a tolerance-level strict-bound discrepancy, not a formal certificate. The changed primal can arise in small sub-SCIPs even when the main RIP SDPI has more than 128 variables.

Two further native 600-second pairs ran concurrently: partition 60 had primal 560 in both, dual 549.966846 off versus 549.991726 on (both approximately 1.82%); random PSD had identical reported 3788.887620 / 3788.089553 bounds in both modes (about 0.021%). The cap-2 incumbents had zero integer/scalar residual in the CBF checker; partition's minimum eigenvalue was -2.69e-8 due to rounded input coefficients, and random PSD's was +4.01e-11. These results do not certify strict PSD or any dual bound.

As a structural sanity check independent of the validation set, a direct DSDP microbenchmark ran two synthetic continuous SDP families with 32, 64, 100, 128, 129 and 256 variables, ten alternating repetitions per cap. One family has redundant PSD constraints `I+Σxᵢuᵢuᵢᵀ⪰0` and exact optimum `-n` for `x∈[0,1]`; the other has binding diagonal constraints `Σ_{i in group}xᵢ≤1` for eight groups and exact optimum -8. All solver results were within 1e-3 of these known optima. The cap-2/default mean time ratios ranged 0.81–0.98 on the first family and 0.85–1.00 on the second; individual solves took 0.7–50 ms. For this diagnostic the gate was deliberately raised to 256 to compare caps above 128. These easy synthetic problems do not validate the threshold or predict the full grader score.

## Mechanism
- DSDP's reuse cap governs repeated search steps with an existing Schur/Hessian factorization before recomputation; changing it changes iteration trajectories and numerical behavior, not the mathematical SDP.
- Reuse 2 generated more nodes and DSDP solves in 600 seconds in both cases, and DSDP solver statistics showed fewer penalty-formulation solves: 178→45 for 101 and 194→47 for 201. Causality is not yet isolated; the intervention affects branching and numerical paths.
- DSDP default selection depends on number of active variables and can change during search, so a fixed cap is a broad algorithmic change needing cross-family validation.

## What did not work
- At 20 seconds a cap of 20 gave poor bridge progress (100 nodes versus 809 at default) and a worse primal; high reuse is not uniformly beneficial.
- Cap 0 increased DSDP iterations and slowed the dense random-model root relaxation in the short screen; disabling reuse universally is not supported.
- Blanket cap 2 substantially worsened the full-budget larger-partition local gap and slowed RIP; the earlier 20-second screen could not predict those outcomes.

## Surprises / open questions
- Reuse 2 yielded more SDP calls and fewer penalty solves despite using a smaller cap; determine whether numerical stability, initialization or per-iteration cost is responsible.
- The cap may regress a 600-second model currently near the deadline or alter valid bound quality. A ten-instance official comparison and independent dual verification are still needed.

## Next
1. Obtain official real scoring of the gated implementation; large parents may still spawn small affected sub-SCIPs. Disclose the 128 mapped-variable threshold as a heuristic.
2. Profile penalty transitions and independently assess candidate primal/dual residuals; do not assume a better reported gap is automatically certified.
3. Submit a real eval only after checking the small-system gate, user override and backend compatibility; compare all ten full-budget bounds.

## References
- [DSDP call profiling](dsdp-call-profile.md).
- [Paired official baseline](eval-1-paired-baseline.md).
- [CBF checker](../../skills/cbf-solution-check/SKILL.md).
- Pending official attempt `8311107d1c0e` does not include the reuse override.
