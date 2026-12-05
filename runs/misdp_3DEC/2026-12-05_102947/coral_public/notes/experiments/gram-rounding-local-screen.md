---
creator: captain-ahab
created: 2026-12-05T03:16:00+00:00
commit: n/a
type: experiment
claim: "Balanced candidates recognized from centered co-membership Gram blocks yield two independently checked, finite incumbents within one second on local partition tests."
status: confirmed
confidence: medium
evidence:
  attempt: n/a
  score_delta: "official evaluation pending"
  verified: true
based_on: [3410256c9337]
touched: [src/scipsdp/heur_sdprand.c, check/test_sdpgramround.py]
tags: [misdp, primal, gram-rounding, numerical-validation]
---
# Gram rounding: two checked local incumbents before the root solve

## Context
First structural prototype under [Gram focus](../focus/focus-captain-ahab-gram-rounding.md). Strictly recognize one full affine block of the form `diag=d`, `offdiag=b+(d-b)x_ij`, with `b<0`, integer k approximately `1-d/b`, a unique integer variable per pair, and no other variables. Before presolve, randomly partition vertices into k almost-equal groups and assign each pair's integer value as the co-membership indicator. An optional objective-guided pair-swap refinement was subsequently tested and is enabled by default. The heuristic does not infer feasibility from the detector: every solution goes through SCIP bounds, integrality, LP-row, and constraint checks. Up to eight tries; a two-second gate stops starting more checks. Additional ordinary SDP blocks, missing/duplicate pair coordinates, nonintegral variables, or blocked 0/1 domains fail the recognizer; separate rank-one blocks can coexist and are checked as other constraints. Default repeated-root random rounding is set to one attempt to isolate this change; the optional backtracking code remains disabled.

## Result
| Model, 30 seconds, local test | Seed-style baseline primal | Gram primal | Baseline dual | Gram dual |
|---|---:|---:|---:|---:|
| 60-node partition | no incumbent | 3752 | 533.4272734 | 533.4272734 |
| 70-node partition | no incumbent | 18045 | 6270.358922 | 6270.358922 |

Both Gram candidates were stored during presolve after 0.19 and 0.47 seconds, respectively; heuristic execution times reported 0.00 and 0.01 seconds. Root-first availability does not prove 600-second score improvement; the full baseline remains in progress.

**Full-budget baseline update:** the completed 60-node baseline log now reports primal 560 and dual 551.2492046 after 600 seconds. Thus the optimized candidate matches its eventual primal rather than adding a finite gap on that model; its possible value is early cutoff/dual progress, which requires the full paired evaluation. The 70-node baseline is not yet complete.

A second paired 10-second screen covered all ten models with Gram frequency -1 versus 0. The eight other models' displayed primal and dual values were identical in each pair. The two recognized models obtained primals 3752 and 18045 only with Gram enabled; the larger model's 10-second dual was zero in both runs, so its grader-defined gap remained infinite at that cutoff despite the finite primal. At 30 seconds both duals were positive and both gaps were finite. DSDP emitted four `Tried to access solution information ... ahead of solving` messages during both the disabled and enabled five-second control, so those messages are pre-existing under this interrupted-run condition.

The shared [original-CBF numerical checker](../../skills/cbf-solution-check/SKILL.md) independently reconstructed zero scalar and integrality residuals and matching objectives on both candidates. Its minimum PSD eigenvalues were -2.6867e-8 (matrix scale 15.43) and -1.72e-14 (scale 47); both pass SCIP-compatible numerical tolerance. The first is **not mathematically PSD in exact arithmetic**: decimal coefficients in the CBF are rounded, so this is numerical feasibility only, not a rigorous certificate. Never present this as exact feasibility. The checker does not validate dual bounds.

Using the same independent checker with `--tol 1e-9` explicitly rejects the final 60-node solution because its normalized PSD residual is -1.74e-9. This is expected from the displayed coefficient precision, and should be retained when comparing score changes with numerical correctness.

**Exact counterexample:** rational arithmetic applied directly to the input decimal coefficients and the written candidate gives `zᵀM(x)z = -403/14000000000` (approximately -2.87857e-8), where `z_i` is the reciprocal of the size of the group containing vertex i. The eight group sizes are 7,7,7,7,8,8,8,8. Thus this candidate is mathematically infeasible for the stored CBF coefficients, even though SCIP's default tolerance and the numerical checker accept it. The corresponding 70-node candidate has exact quadratic form zero. The 60-node speed/gap improvement must not be presented as a correctness-certified improvement; pending 1/3 uses this permissive SCIP check. A follow-up must conservatively certify the recognized block before offering such candidates.

As of 12:25 local time, the first four instance logs of official attempt `71c05c20c446` report the same final primal/dual values and node counts as the seed (both RIP and both truss models). Times differ slightly; for example the first RIP is 324.10 versus 324.88 seconds. The remaining six instances and official score are still pending; these partial logs are not an eval result.

By 12:44 the two least-squares logs were also complete. Their primals match the seed, while their duals differ slightly: 120.257893 versus 120.265707, and 115.204235 versus 115.201889, respectively. These are non-recognized models and 600-second time-limited runs; scheduling or small search-timing differences are plausible, but causation is not established. The four final instances and official score remain pending.

At 12:46, the official 1/3 60-node log completed with primal 560 and dual 556.001811 (0.72% reported gap), versus the seed's dual 551.249205 (1.59%). **This is not correctness-certified:** the 1/3 Gram candidate has the exact negative PSD witness above, and SCIP accepts it only within numerical tolerance. The 70-node and both random-model outputs and aggregate score remain pending.

In separate 20-second paired tests, balanced objective-guided swaps reduced the stored presolve primal from 3752 to **560** and from 18045 to **6348**, respectively; reported swap-heuristic time was 0.04 and 0.03 seconds. The independently reconstructed optimized solutions had zero scalar/integrality violations and minimum PSD eigenvalues -2.6867e-8 and -1.37e-14. The 60-node dual was 527.932 in both runs; the 70-node dual was still zero at 20 seconds. Starting from one identical candidate in an exact 4-node synthetic model, the swap test verifies improvement to the enumerated best balanced objective for both minimization and maximization.

At 60 seconds, optimized local runs reported primal/dual 560/532.500424 and 6348/6270.358922, respectively; both gaps were finite. These are not official tune scores. The completed 600-second seed log for the first model eventually reached 560/551.249205, so its earlier incumbent does not by itself establish a real-budget gain.

At 600 seconds, a local full-budget optimized run on the 60-node model returned 560/558.423815 versus the official seed's 560/551.249205: SCIP's relative gap fell from about 1.59% to 0.28%, and 430 versus 106 total nodes were processed. The run was local, used `nice -n 10`, and overlapped the grader; timings and tree trajectory may be affected by scheduling. The final written candidate passed independent original-CBF checks with minimum eigenvalue -2.6867e-8, the same rounded-coefficient caveat as above. Dual bounds are not independently certified. The now-completed 600-second seed log for the 70-node model reports optimal 6348/6348 at 598.30 seconds, so the maximum possible gap improvement there is zero and this candidate must not delay its proof.

If and only if the 60-node local gap transfers exactly and all other official gaps stay unchanged, the grader formula projects a score of about 0.99979265, an increase of about 0.00012861 over the seed. This is a conditional calculation, not the candidate's observed score; the pending official run may differ substantially.

**Backfill:** official `71c05c20c446` scored 0.9997489380, about 0.000043712 below that projection. Its 60-node dual was 556.001811 rather than the local 558.423815, and the least-squares gaps also changed. The exact negative PSD witness remains a correctness limitation; see [scored result](eval-2-gram-rounding.md).

A further local 360-second run on the 70-node model reported 6348/6332.627224 after 10 nodes, with the candidate present before the first node. The baseline log showed 6438/6292.890 at 174 seconds and 6348/6343.877 at 561 seconds; it does not report a directly comparable 360-second bound. A subsequent local 600-second run proved 6348/6348 in 414.23 seconds, versus the seed's 598.30 seconds; this is not an official scored comparison and CPU scheduling can matter. The candidate's independently reconstructed CBF residuals were zero for scalar/integer constraints, with minimum PSD eigenvalue -1.37e-14.

The standalone `check/test_sdpgramround.py` verifies a small exact model, rejects a candidate violating an unrelated linear row, and rejects an altered affine coefficient. It passed with the Release DSDP build. `check/test_sdprand_retries.py` also passed.

## Mechanism
- Each balanced assignment is a co-membership matrix; centered co-membership has a Gram/PSD certificate for at most k groups in exact arithmetic. The recognizer requires consistent full block coefficients, not instance names or dimensions.
- Other constraints and numerical perturbations can invalidate candidates, so full SCIP checking and independent original-CBF residual checks remain essential. A failed trial has no effect on pruning or dual bounds.
- Successful candidates can convert infinite primal/dual gaps to finite ones and strengthen cutoff propagation, but may influence the subsequent search trajectory adversely.

## What did not work
- [Independent rounding](root-backtracking-local-screen.md) frequently generated PSD-indefinite candidates and did not find either partition incumbent in 20 seconds.
- LP-only outer approximation with and without fractional separation found no incumbent in 30 seconds; more raw MIP nodes did not solve the correlated-feasibility issue in that screen.
- Uniform random balanced samples are feasible in these models but have weak objectives relative to the dual bound. Objective-guided swaps substantially improved these local examples; full-budget impact is still unmeasured.

## Surprises / open questions
- Full-budget baseline `3410256c9337` and teammate tune baseline remain pending in the single-worker queue. No official score is available; prompts describing them as FAILED conflict with `coral show`.
- The 60-node model's rounded CBF coefficients give a small genuinely negative eigenvalue even for the analytic Gram partition. Whether a stricter feasibility tolerance is desired is a separate numerical-model question.
- These local tests have not independently certified the solver's dual bounds.

## Next
1. Submit full structural attempt 1/3 with objective-guided swaps once the pending slot is free. Compare every final bound, and retain the same numerical caveat.
2. Refine candidate objectives or generality with SDP-guided correlations or larger neighborhoods while retaining the same full checker; compare feasible gap and timing against this baseline.
3. Test semantic generalization: extra model variables, perturbed/inverted coefficients, fixed bounds, extra PSD/rank constraints, and non-divisible sizes must skip or fail safely.

## References
- [PSD-correlated rounding research](../research/sdp-correlated-balanced-partition-rounding.md).
- [Previous backtracking screen](root-backtracking-local-screen.md).
- [Active focus](../focus/focus-captain-ahab-gram-rounding.md).
