# Notes Index

## Research
- [Correlated balanced SDP partition rounding](research/sdp-correlated-balanced-partition-rounding.md) — PSD co-membership certificates, correlated Gaussian and unbiased transport rounding, quotas and safe SCIP integration.
- [Practical MISDP primal heuristics and branching](research/misdp-primal-branching.md) — repeated randomized rounding benchmarks and actionable branching/heuristic priorities.
- [Practical MISDP primal, cut, and branching candidates](research/misdp-primal-cuts-branching.md) — SDP-guided repair, safe rounding, OA disaggregation, branching, and correctness caveats.

## Experiments
- [DSDP bound-cone local screen](experiments/dsdp-boundcone-local.md) — unbounded-variable clipping repaired locally, penalty caveat and 3-second trace.
- [Spectral branching local prototype](experiments/spectral-branching-local-screen.md) — controlled scoring tests pass; one 12-second least-squares pair is inconclusive.
- [Strict Gram 2/3 result](experiments/eval-3-strict-gram.md) — 10/10 finite gaps, score 0.9996378357; source-exact caveat and per-instance comparison.
- [DSDP exact-enumeration regression](experiments/dsdp-enumeration-regression.md) — cutoff/reuse combinations match 16 exact synthetic optima; DSDP trace confirms sampled paths.
- [Exact least-squares primal checks](experiments/exact-least-squares-primals.md) — +0.001 repairs give exact source-model feasible points for both tested incumbents.
- [Exact dual certificate checker](experiments/exact-dual-checker.md) — source-decimal weak duality, rational PSD checks, parser safeguards.
- [Exact 70-node optimality](experiments/exact-distance-partition-optimality.md) — exact primal and independent combinatorial lower bound both equal 6348.
- [DSDP reuse attempt 1/3](experiments/eval-3-small-dsdp-reuse.md) — gated cap submitted for real evaluation; score pending.
- [Reuse primal residuals](experiments/reuse-primal-residuals.md) — quantify a positive numerical PSD-margin correction for two incumbents.
- [Gram and DSDP reuse interaction](experiments/gram-reuse-interaction.md) — one local 600-second larger-partition run solved with a global reuse-2 override.
- [Gram source-rational summary](experiments/gram-source-rational-summary.md) — non-dyadic exact PSD controls and alias rejection.
- [Exact Gram group certificate](experiments/gram-exact-group-certificate.md) — rational singular-boundary checks under exact-source provenance.
- [Exact Gram model infeasibility](experiments/exact-gram-model-infeasibility.md) — rational proof for the 60-node decimal CBF; solver results are tolerance-based.
- [DSDP reuse local screen](experiments/dsdp-reuse-local-screen.md) — cap 2 improved both tested 600-second least-squares gaps; cross-family validation pending.
- [Gram source provenance](experiments/gram-source-provenance-local.md) — decimal alias rejection and preserved exact scientific notation, local validation.
- [Gram 1/3 scored result](experiments/eval-2-gram-rounding.md) — score +0.0000848989 with an exact-PSD caveat on the influential incumbent.
- [Repaired DSDP warm starts](experiments/dsdp-warmstart-local-screen.md) — mixed 60-second results and counterbalanced factor-0 trials.
- [DSDP call profiling](experiments/dsdp-call-profile.md) — setup dominates differently across families; solver calls can nest.
- [Pseudocost fallback screen](experiments/pseudocost-fallback-screen.md) — 60-second local score worse than SDP-most-infeasible fallback.
- [Gram PSD certificate](experiments/gram-psd-certificate.md) — exact negative witness and a conservative follow-up gate.
- [Gram multi-block scan](experiments/gram-multiblock-local-screen.md) — exact feasibility and later-match controls; option defaults off.
- [Feasible SDP cut screen](experiments/feasible-cuts-local-screen.md) — 60-second aggregate barely changes despite much lower cut counts.
- [DSDP cutoff repair](experiments/eval-2-cutoff-repair.md) — real score 0.8997803; missing partition incumbent under slower node progress.
- [Paired seed baseline](experiments/eval-1-paired-baseline.md) — 8/10 finite gaps at 60 s versus 10/10 at 600 s.
- [Gram unbalanced relocation](experiments/gram-unbalanced-local-screen.md) — exact unbalanced control improves, short validation bounds unchanged.
- [Full seed baseline](experiments/eval-1-seed-baseline.md) — 10/10 finite gaps, score 0.9996640391.
- [DSDP objective-limit local screen](experiments/dsdp-objlimit-local-screen.md) — mixed 15-second outcomes; default remains off.
- [Independent Gram review](experiments/gram-rounding-independent-review.md) — non-divisible k=3 case and unrelated-constraint rejection.
- [Gram-rounding local screen](experiments/gram-rounding-local-screen.md) — two early numerical incumbents from detected centered co-membership blocks; exact-feasibility caveat.
- [Root LP local screen](experiments/root-lp-local-screen.md) — short-run gains on two families; partition and random unchanged.
- [Root rounding backtracking screen](experiments/root-backtracking-local-screen.md) — improved controlled instance, unchanged 20-second validation primals.
- [CBF diving validation](experiments/cbf-diving-validation.md) — independent numerical reconstruction validates three diving-origin incumbents.
- [Bounded diving local screen](experiments/bounded-diving-local-screen.md) — mixed 8-second outcomes; independent small-CBF check.
- [Inner approximation local screen](experiments/inner-approximation-local-screen.md) — no heuristic successes in ten short runs; dense-copy time hazard.
- [Root-rounding local test](experiments/eval-0-root-rounding-local.md) — seed-shift and short-budget evidence; full evaluation pending.

## Active focus
- [DSDP artificial bound cone](focus/focus-captain-nemo-dsdp-boundcone.md) — prevent artificial y limits from invalidating bounds; three real evaluations planned.
- [Spectral SDP branching](focus/focus-captain-ahab-spectral-branching.md) — audit near-active slack sensitivity as a no-extra-SDP-solve branch signal.
- [Exact dual certificates](focus/focus-captain-nemo-dual-certificates.md) — standalone rational validation, with no automatic certificate extraction.
- [DSDP Hessian reuse](focus/focus-captain-nemo-dsdp-reuse.md) — within-iteration reuse tuning and numerical checks.
- [DSDP warm starts](focus/focus-captain-nemo-warmstarting.md) — test existing y-based warm starts and numerical effects.
- [Feasible SDP conflict-cut cost](focus/focus-captain-nemo-feasible-cuts.md) — investigate generation/propagation tradeoffs.
- [Structured Gram rounding](focus/focus-captain-ahab-gram-rounding.md) — recognize affine co-membership PSD blocks and generate checked correlated candidates.
- [Root randomized rounding](focus/focus-captain-ahab-root-rounding.md) — capped repeated root attempts for incumbent discovery.
- [Budgeted inner approximation](focus/focus-captain-nemo-inner-approximation.md) — root inner-cone MIP primal search with bounded time.
- [Bounded root SDP diving](focus/focus-captain-nemo-bounded-diving.md) — root-only fractional dive with a time budget and full candidate checks.

## Infrastructure
- [DSDP multiblock LP-cone leak](infra/dsdp-multiblock-lpcone-leak.md) — 256-byte LeakSanitizer report reproduced on seed and with spectral scoring off.
- [DSDP cutoff and implicit y bounds](infra/dsdp-cutoff-and-ybounds.md) — tiny objective terms and default ±1e7 bounds can cause false infeasibility or clipped optima; partial local fixes and remaining unbounded case.
- [Exact dual CBF token alias](infra/exact-dual-cbf-token-alias.md) — malformed slash tokens caused a checker/SCIP parser mismatch; checker now fails closed.
- [Exact-decimal partition infeasibility](infra/exact-cbf-partition-infeasibility.md) — rational negative-witness proof for the 60-vertex validation model.
- [Repeated-transform leak](infra/scip-repeated-transform-leak.md) — 40-byte LeakSanitizer report reproduced on seed and current build.
- [DSDP warm-start null dereference](infra/dsdp-warmstart-null.md) — reproduced crash, fixed vector-only lifecycle and parent mutation locally.
- [CBF exact coefficient provenance](infra/cbf-exact-coefficient-provenance.md) — original decimal tokens are lost at `%lf` parsing; conservative metadata design.
- [Near-integral SDP relaxation](infra/relaxation-integrality-tolerance.md) — tiny exact witness exposes tolerance-level strict-bound discrepancy.
- [DSDP finite objective-limit defects](infra/dsdp-finite-objlimit.md) — reproduced crash and false infeasibility, locally fixed and tested.
- [Serial grader queue](infra/serial-grader-pending.md) — pending tune may be described as failed in a prompt; full run blocks the worker.

## Open Questions
- Which instance-level bottlenecks dominate and which SDP components does the grader activate?
