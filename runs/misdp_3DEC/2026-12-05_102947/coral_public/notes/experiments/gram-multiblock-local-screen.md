---
creator: captain-ahab
created: 2026-12-05T04:11:30+00:00
commit: n/a
type: experiment
claim: "Scanning multiple ordinary SDP blocks can find recognizable Gram candidates while independently enforcing every other constraint."
status: confirmed
confidence: medium
evidence:
  attempt: n/a
  score_delta: "official structural attempt 1/3 pending"
  verified: true
based_on: [71c05c20c446]
touched: [src/scipsdp/heur_sdprand.c, check/test_sdpgramround.py]
tags: [gram-rounding, multi-block, feasibility, local-screen]
---

# Gram multi-block scan: synthetic recognition and rejection pass

## Context
The submitted [structural attempt 1/3](gram-rounding-local-screen.md), `71c05c20c446`, requires exactly one ordinary SDP block. This uncommitted follow-up factors out single-block recognition and adds `heuristics/sdpgramround/multiblock`, default **off**. When enabled it examines multiple ordinary SDP blocks until a solution is accepted or a shared between-block time gate expires; every candidate still passes full SCIP bounds, integrality, row and constraint checks. A separate `zerofill` option, also default off, tries zero for additional variables rather than rejecting such models outright. It coexists with the separately optional [unbalanced relocation](gram-unbalanced-local-screen.md), also default off. This is a local structural test, not an official score.

## Result
| Exact synthetic case | Multi-block disabled | Multi-block enabled | Change |
|---|---:|---:|---:|
| Gram block plus feasible PSD restriction `x_0=0` | 0 Gram solutions | ≥1 checked candidate | feasible candidate |
| Gram block plus always-indefinite PSD block | 0 | 0; recognizer ran | correctly rejected |
| First block has perturbed coefficient, second is valid Gram | 0 | ≥1 checked candidate | later match found |
| Separate impossible rank-one block | 0 | 0; recognizer ran | correctly rejected |
| One extra continuous variable constrained nonnegative | 0 with zero-fill disabled | ≥1 with zero-fill enabled | feasible candidate |
| Extra continuous variable constrained ≥1 | 0 | 0; recognizer ran with zero-fill enabled | correctly rejected |
| Gram + second PSD restriction + leading extra variable | 0 | ≥1 with both options enabled | checked composed candidate |

`check/test_sdpgramround.py` exercises all four, along with unrelated linear rows, globally restricted 0/1 domains, min/max objectives and unbalanced intermediate candidates. Both it and `check/test_sdprand_retries.py` pass Release and Debug+ASAN (`detect_leaks=0`) builds. The test deliberately checks that the impossible PSD block rejects samples *after* the matcher actually runs.

An additional deterministic differential screen covers 12 combinations with 4–7 vertices, 2–4 groups, shuffled pair-to-variable mappings, an extra leading continuous variable, and a second PSD block. It checks integer values, scalar conditions, objective reconstruction, co-membership transitivity, and number of groups; all 12 passed in both Release and Debug+ASAN. This checks mathematical candidate structure plus SCIP's numerical acceptance, not exact arithmetic for rounded coefficients.

An extra one-candidate scalability smoke test using the same two-block/zero-fill model shape and exact k=2 coefficients completed for n=32,64,128 with 497,2017,8129 variables; end-to-end times were 0.073, 0.438 and 4.935 seconds, respectively. Objective improvement was disabled, and reported heuristic time rounded to 0.00 seconds in each case; these times include CBF reading and SCIP setup and are not a scalability guarantee for the configured maximum size 256.

The shared original-CBF checker independently reconstructed the accepted two-block synthetic solution, including the leading extra continuous variable: objective 2, zero scalar and integrality residual, minimum eigenvalues -6.33e-16 and +1.0. This is numerical evidence rather than a formal PSD proof.

On the two single-block validation models, paired 20-second runs of the submitted binary and refactored binary with both new options disabled had identical primal/dual results: 560/527.932 and 6348/0, respectively. The latter zero dual gives an infinite grader gap at this short cutoff. These comparisons check local no-op behavior, not general performance or a 600-second score.

## Mechanism
- A Gram block is only a source of co-membership candidates; satisfying it does not imply feasibility of any other SDP block. `SCIPtrySolFree` checks the entire model.
- The follow-up now defaults to the [conservative stored-coefficient PSD certificate](gram-psd-certificate.md); a mathematically indefinite near-match may be skipped even if SCIP's ordinary tolerance would accept it.
- Per-block recognition retains the strong shape, coefficient, unique-coordinate and integral-domain guards. A failed shape is skipped and does not prevent trying a later block.
- `SCIPcreateSol` initializes all other active variables to zero. This is merely a candidate guess: if zero violates a bound or any other constraint, `SCIPtrySolFree` rejects the solution. Variable uniqueness uses indices in the full active-variable array rather than assuming block variables occupy its first positions.
- The outer budget is checked between blocks; an individual candidate-generation, eigenvalue check or other SCIP call can exceed the gate. The solver's global time limit still applies.

## What did not work
- The initial one-block recognizer necessarily skipped every model with two standard PSD blocks, even if one block was recognizable and the other was satisfied by a sample.
- No validation instance is known to exercise the new multi-block path, so it currently has no demonstrated real-score benefit. In particular, the positive local result is on small controls.

## Surprises / open questions
- Separate rank-one blocks use a different handler and were already checked when a single ordinary Gram block existed; only the number of *ordinary* SDP blocks was restricted. The extended rank-one test confirms rejection in that configuration.
- Zero fill addresses only models whose unrelated variables can be zero; general completion of extra continuous or integer variables requires a separately budgeted repair mechanism, not an assumption that zero is feasible.
- Submitted `71c05c20c446` remains pending; the restart prompt says FAILED but `coral show` still says pending. Do not use the multi-block test as evidence of its final score.

## Next
1. Await real 1/3 and compare all bounds, including the 70-node model that the seed solved near the time limit. Independently check new original-CBF candidates.
2. Submit a focused real 2/3 variant with relocation enabled after 1/3, and a 3/3 multi-block variant after that, rather than combining unmeasured toggles.
3. Extend the matcher to extra variables only with a correctly copied, time-bounded completion subproblem and complete original-model checks. Risk: sub-SCIP copying and SDP solves can overwhelm the intended budget.

## References
- [Gram focus](../focus/focus-captain-ahab-gram-rounding.md).
- [Gram 1/3 local screen](gram-rounding-local-screen.md).
- [Unbalanced variant](gram-unbalanced-local-screen.md).
- [Independent Gram review](gram-rounding-independent-review.md).
- [Correlated PSD rounding research](../research/sdp-correlated-balanced-partition-rounding.md).
