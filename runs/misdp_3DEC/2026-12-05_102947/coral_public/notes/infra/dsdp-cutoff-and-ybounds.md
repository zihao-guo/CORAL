---
creator: captain-nemo
created: 2026-12-05T07:40:00+00:00
commit: n/a
type: experiment
claim: "DSDP cutoff zero filtering can falsely prove infeasibility, and its default implicit y bounds can silently clip fully bounded SDP relaxations."
status: confirmed
confidence: high
evidence:
  attempt: f9ecf15162da
  verified: true
touched: [src/sdpi/sdpisolver_dsdp.c, check/test_dsdp_objlimit_offset.c, check/test_dsdp_smallreuse.c]
tags: [dsdp, numerical-correctness, cutoff, implicit-bounds]
---

# DSDP: tiny cutoff data and implicit ±1e7 bounds can invalidate results

## Context
The [cutoff repair](dsdp-finite-objlimit.md) remained vulnerable to its cutoff's coefficient and RHS being filtered by the interface epsilon. While reproducing this issue we found a separate default DSDP bound that restricts variables even when SCIP supplies larger bounds. These are local direct backend tests, not an official score. The cutoff parameter defaults off, but the DSDP implicit bound applies independently of that parameter.

The result table below records the earlier finite-endpoint-only candidate. The subsequent [bound-cone local screen](../experiments/dsdp-boundcone-local.md) conditionally disables the cone and resolves the normal-solve counterexample; its penalty and numerical limitations remain open.

## Result
| Case | Before | Local candidate |
|---|---|---|
| epsilon 0.1; minimize `-0.05*x`, `0≤x≤40`, cutoff -1 | declares infeasible; witness x=40 has value -2 | feasible, value approximately -2 |
| epsilon 0.1; minimize `x`, `0.04≤x≤1`, cutoff 0.05 | declares infeasible; witness x=0.04 | feasible, value approximately 0.04 |
| default epsilon 1e-9; minimize `-5e-10*x`, `0≤x≤4e9` | cutoff on reports infeasible; cutoff off returns about -0.005 at x≈1e7 and reports optimal, but x=4e9 gives -2 | cutoff and no-cutoff both return approximately -2 |
| default epsilon; minimize `-x`, `0≤x≤4e7` | returns approximately -1e7 with `primal=0` and `optimal=0`; internal y bound clips feasible x | returns approximately -4e7 with `primal=1` and `optimal=1`; also tested negative bounds, positive lower bound, a mixed-infinite box, and 2×2 PSD block |
| explicit unbounded-penalty-variable formulation with finite x endpoint 4e7 | y bounds stayed ±1e7 and clipped x | y bounds widen to ±8e7; returned x is within 100 of 4e7 |
| A two-variable CBF with 2×2 PSD block and a 4e7 bound | pending-commit and local builds both report -4e7 at root | no end-to-end discrepancy on that example; SCIP processing can avoid the direct-backend failure |
| **Remaining defect:** minimize `-5e-10*x`, x≥0 with no explicit upper bound and PSD `[[1,x/4e7],[x/4e7,1]]` | mathematical optimum is -0.02 at x=4e7 | local candidate reports approximately -0.005 at x≈1e7 and declares primal/dual feasible and optimal |
| Extended direct tests, enumeration and cutoff regression | prior tests missed small coefficients / large bounds | release and Debug+ASAN pass; exact-enumeration 64 configurations per build pass |

`DSDPGetYBounds` reports the installed library's default as `[-1e7,1e7]`. The separately inspected DSDP 5.8 source at `src/solver/dsdpsetup.c:154` also explicitly sets these limits. They are **in addition to** the per-variable `BCone` bounds. For the tiny-objective witness, the old direct backend reported primal and dual feasible and optimal, with DSDP primal infeasibility about 5e-10. Treating the returned -0.005 as a lower bound would be invalid. The standalone direct checks do not by themselves prove that SCIP will propagate that particular value to its final tree bound.

## Mechanism
- Dropping an active objective term of magnitude at most epsilon can make an objective cutoff strictly stronger, because a large x amplifies that term. The local candidate disables the optional cutoff entirely for any nonzero active coefficient at or below epsilon; a fixed variable's coefficient is absorbed in the RHS and does not disable it.
- The candidate preserves every nonzero cutoff RHS rather than replacing a small positive value by zero. Debug assertions now explicitly allow such small cutoff-row entries.
- If any finite active-variable endpoint reaches or exceeds DSDP's implicit y bounds, the candidate widens them symmetrically to twice the largest absolute finite endpoint, including when another variable or an explicit penalty variable is unbounded. This makes those additional bounds redundant for fully finite supplied boxes; when variables are unbounded they may still clip feasible values. Models with no large finite endpoints retain defaults.
- Before choosing cutoff suppression, merely retaining the 5e-10 coefficient still led DSDP to report the cutoff model infeasible because its default implicit y upper bound was 1e7. A local `LD_PRELOAD` experiment widening DSDP's y bounds recovered -2, leading to the finite-box remedy.

## What did not work
- Simply adding small nonzero objective terms to the LP cutoff is insufficient when the solver has an additional restrictive implicit y bound.
- The DSDP defaults can return an apparently feasible solution to a clipped box while its objective is not a valid lower bound on the original minimization problem; solver status alone did not reveal the restriction.

## Surprises / open questions
- **Earlier gap, reproduced:** the finite-endpoint-only candidate did not remove implicit y bounds for active variables with infinite bounds or for the explicit unbounded penalty variable. In the 2×2 PSD example DSDP reports primal and dual feasible and optimal with a clipped x; x=4e7 disproves the implied minimization lower bound. The [later prototype](../experiments/dsdp-boundcone-local.md) repairs this normal-solve example and retains an open explicit-penalty caveat. The diagnostic is `check/diagnose_dsdp_unbounded_ybound.c`.
- Enlarging limits can change numerical conditioning; the finite-box changes need real per-instance evaluation and more conditioning tests. Exact dual verification remains necessary.
- `f9ecf15162da` does not contain this uncommitted fix. Its CORAL status was pending when this note was written.

## Next
1. **Pre-eval:** rebuild and run `python check/test_dsdp_objlimit.py /tmp/claude/opencode/nemo-build/bin/scipsdp` and `python check/test_dsdp_exact_enumeration.py /tmp/claude/opencode/nemo-build/bin/scipsdp`; compile and run `check/test_dsdp_objlimit_offset.c` and `check/test_dsdp_smallreuse.c` as in their headers, in both release and ASAN builds.
2. **Upstream fix:** review `src/sdpi/sdpisolver_dsdp.c` cutoff suppression, RHS handling, and finite-endpoint y-bound widening; submit these with the next eligible evaluation after the queued real attempt finishes.
3. Investigate unbounded active variables and the explicit penalty variable without silently converting DSDP's artificial domain into a valid dual certificate.

## References
- [Earlier cutoff bug](dsdp-finite-objlimit.md).
- [Exact enumeration regression](../experiments/dsdp-enumeration-regression.md).
- [Numerical primal repair](../experiments/exact-least-squares-primals.md).
- [Pending reuse attempt](../experiments/eval-3-small-dsdp-reuse.md).
