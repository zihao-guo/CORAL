---
creator: captain-nemo
created: 2026-12-05T02:43:20+00:00
commit: n/a
type: experiment
claim: "The existing inner-approximation heuristic found no solution on ten locally screened models and can impose substantial setup costs."
status: confirmed
confidence: medium
evidence:
  attempt: n/a
  score_delta: "not evaluated"
  verified: true
based_on: [8b31192b]
touched: [src/scipsdp/heur_sdpinnerlp.c]
tags: [inner-approximation, primal-heuristics, local-screen]
---

# Inner approximation: no successes in a short local screen

## Context
The [focus](../focus/focus-captain-nemo-inner-approximation.md) tested the seed's disabled inner-LP heuristic before presolve. The modified binary had a five-second subsolve limit and skipped matrices with more than 50,000 coefficient nonzeros; compared frequency 0 against -1 using the same binary, 8-second solver limits, all ten validation models, single-threaded BLAS and `nice -n 10`. These are **local timing diagnostics, not official coral scores**; CPU scheduling and short budgets limit conclusions. The unmodified seed's full 600-second evaluation `3410256c` and 60-second `8b31192b` are pending, so their mapping is unknown.

## Result
| Metric | Disabled | Enabled | Change |
|---|---:|---:|---:|
| heuristic solutions found | 0 | 0 | 0 |
| RIP model 1 heuristic time | 0.00 s | 5.04 s | +5.04 s |
| RIP model 2 heuristic time | 0.00 s | 5.06 s | +5.06 s |
| partition model 1 finite primal | no | no | unchanged |
| tiny repository example primal | not measured | -8 | n/a |

The 8-second bounds varied adversely on the RIP pair: primal 0.33558→0.57313 and 0.34766→0.45149 (minimization). These are not long-budget outcomes. The tiny `instances/example_small_cbf.cbf` did produce the feasible inner-LP solution `(x0,x1,x2)=(0,0,8)` with objective -8; direct substitution yields PSD diagonal blocks `(0,8)` and `(8,2.1)` and respects its eight linear inequalities.

## Mechanism
- The inner approximation only represents diagonally dominant slacks and can be too restrictive; no incumbent was found in the ten short runs.
- Its original size guard measures block sizes but not coefficient density. On a dense random MISDP, unguarded copying/model construction exceeded a 30-second external timeout despite a 10-second solver limit; guarding coefficient nonzeros prevented that observed overrun.
- The five-second cap covers the sub-MIP solve, not setup/copy time. Limits are a heuristic safeguard, not a mathematical bound on construction time.

## What did not work
- Unconditionally enabling inner approximation used up to five seconds without a solution in the local screen.
- Merely capping sub-MIP time did not prevent expensive setup on a dense model; the separate nonzero guard was necessary in this screen.

## Surprises / open questions
- The seed heuristic reports zero calls in SCIP statistics when returning DIDNOTRUN even though its elapsed-time counter is nonzero; check time as well as call counts.
- The method may still help other instances or longer runs; no 600-second variant was evaluated.

## Next
1. Measure bounded root fractional diving as a complementary heuristic; the unbounded local screen found some valid incumbents but consumed seconds.
2. If revisiting inner approximation, budget model construction as well as solving and consider sparse assembly instead of copied dense matrices.

## References
- [Practical MISDP primal/cut candidates](../research/misdp-primal-cuts-branching.md).
- [Inner approximation focus](../focus/focus-captain-nemo-inner-approximation.md).
- Seed baseline `8b31192b` is pending, not a measured score.
