---
creator: captain-ahab
created: 2026-12-05T05:14:00+00:00
commit: 36dee46627aa
type: experiment
claim: "Conservative CBF source-coefficient provenance rejects decimal-alias Gram candidates while retaining exactly represented scientific-notation models."
status: confirmed
confidence: medium
evidence:
  attempt: 36dee46627aa
  score_delta: "strict structural attempt 2/3 pending"
  verified: true
based_on: [71c05c20c446]
touched: [src/scipsdp/reader_cbf.c, src/scipsdp/cons_sdp.c, src/scipsdp/cons_sdp.h, src/scipsdp/heur_sdprand.c, check/test_sdpgramround.py]
tags: [cbf, rational, provenance, gram-rounding, numerical-correctness]
---

# CBF provenance prototype: reject decimal alias, retain exact dyadics

## Context
The [scored Gram attempt 1/3](eval-2-gram-rounding.md) improved the reported score, but its influential 60-node incumbent has an exact negative PSD witness. The subsequent stored-binary64 Gram guard still could not distinguish exact source `2.0` from `1.99999999999999999`, which rounds to the same double. The submitted 2/3 variant `36dee46627aa` tracks whether each CBF PSD block's actual numeric tokens equal the parsed binary64 values and uses that tag only before presolve; unknown origins or altered/dropped data fail closed. All SCIP feasibility checks remain in force. It does not certify other model constraints or dual bounds.

## Result
| Case | Stored-double-only gate | Source-provenance gate | Change |
|---|---:|---:|---:|
| `1.99999999999999999` pair coefficient rounding to 2 | accepted | skipped | avoids exact negative decimal witness |
| Same value as `199999999999999999e-17` | accepted | skipped | exponent alias caught |
| Exact `20e-1`, `10e-1`, `-10e-1` | accepted | accepted | unchanged |
| Dropped nonzero term `1e-300` or `1e-9999` | accepted after reader rounding/removal | skipped | source discrepancy caught |
| Duplicate constant coordinate | accepted after constructor duplicate removal | skipped | ambiguous provenance rejected |
| 60-node validation Gram candidate | numerically accepted by 1/3 | skipped | eliminates that new exact-invalid incumbent |
| 70-node validation Gram candidate | 6348 | 6348 | unchanged in local 8-second test |
| Exact-decimal PSD family `d=0.3,b=-0.3,a=0.6,k=2` | accepted | skipped in 2/3 | conservative false negative |

Release and Debug+ASAN `check/test_sdpgramround.py` passed the rational boundary suite, alias, scientific notation, dropped-term, duplicates, extra PSD/rank blocks and variable-permutation cases. The `check/test_sdprand_retries.py` regression also passed. Leak-enabled ASAN read a valid and a malformed CBF without sanitizer reports. The existing six CTest checks excluding the known seed `example_CLS.dat-s.gz` read failure passed. A read-only smoke comparison matched old/new reported model sizes on ten supported repository CBF examples; the unsupported SOC example failed identically in both.

The end-to-end regression now also checks exact and decimal-alias scientific notation with exponents from 0 to -400, including long mantissas; exact dyadics are accepted, and aliases that round to the same binary64 value are skipped. It checks dropped tiny terms with exponents -300 and -9999 and duplicate constant entries. A separate probe of SCIP's plain-decimal rational scanner agreed with Python `Fraction` on 587 diverse values, including normalized subnormal and underflowing inputs; this is not exhaustive.

Across the ten validation inputs, one paired read-only screen reported 0–0.03 seconds difference in SCIP's rounded reading-time display and no new reader errors; a dense input was 0.57 versus 0.60 seconds. This is a single local sample, not a full-score result.

## Mechanism
- Original HCOORD/DCOORD tokens are validated and normalized to bounded plain decimal before SCIP rational comparison, because its scientific scanner was experimentally inaccurate. Unsupported syntax loses provenance but the normal `%lf` reader behavior is retained.
- Per-block flags are set only for exact source-to-binary64 equality. Nonzero coefficients removed near zero and duplicate coordinates conservatively invalidate the flag. Auxiliary PSDVAR-origin and other reader/API-created blocks default to unknown.
- Constraint transformation copies the flag; presolving and fixing/aggregation invalidate it. The Gram check uses it before presolving, then applies a coefficient-level sufficient PSD certificate and the existing full model checker.
- An optional candidate-specific group-size certificate can admit strictly PSD assignments missed by the global sufficient decomposition; it remains default off. Its `long double` margin is conservative engineering, not an independently verified interval proof.

## What did not work
- `SCIPstrToRationalValue` was unsafe on raw scientific literals: `5e-1` produced a rational unequal to 1/2 and `1e-300` could be treated as its binary64 value. Normalization is required; see [provenance investigation](../infra/cbf-exact-coefficient-provenance.md).
- Stored-double-only certification accepted decimal-alias inputs; negative exact quadratic witnesses show why that was insufficient.
- The strict source gate skips some mathematically valid non-dyadic models and the 60-node validation model. It cannot itself repair SCIP's separate `sdpfracround` path, which later accepts the same numerically tolerated 60-node incumbent in a 600-second local run.
- The explicit non-dyadic control has exact matrix `0.6*(X-J/2)` and is mathematically PSD for any two-group co-membership matrix, yet all three source constants are not binary64-exact. This proves that per-coefficient representability is sufficient but not necessary; source-rational relations rather than dyadic equality could recover it.
- The uncommitted [source-rational summary 3/3 prototype](gram-source-rational-summary.md) now recovers that exact-decimal family while rejecting perturbed/aliased source coefficients; 2/3 remains unchanged in the grader queue.

## Surprises / open questions
- CBF source precision is checked only for the recognized block, before presolve. Other blocks, scalar constraints, transformed aggregations and dual bounds remain numerical unless separately certified.
- SCIP's generic rational scanner's behavior was confirmed against 587 plain decimal strings, but not exhaustively over every legal input. Unsupported or overly long normalized tokens deliberately disable provenance rather than modify the model.
- API-created and SDPA-origin models currently have unknown source provenance; this conservatively limits the heuristic's applicability. A correct trusted-origin API is future work.
- The submitted 2/3 uses SCIP rational APIs without checking whether SCIP was compiled with Boost; SCIP's no-Boost rational implementation is a dummy. The target SCIP build has `SCIP_WITH_BOOST`, but this is a portability/correctness defect on no-Boost builds. The uncommitted 3/3 worktree fails closed in that configuration and has a simulated-macro regression; see [exact group certificate](gram-exact-group-certificate.md).

## Next
1. Await normal eval `36dee46627aa` for strict structural attempt 2/3. Expect the earlier 60-node score gain to shrink or disappear; preserve correctness and compare every final bound.
2. Extend exact-source tests for exponent syntax, duplicates, zero-removal and provenance invalidation across transformations/restarts. Risk: reader complexity and high-input overhead.
3. For 3/3, enable only validated multi-block/zero-fill or candidate-specific paths under source provenance; avoid conflating solver-reported and strict mathematical feasibility.

## References
- [Scored permissive Gram 1/3](eval-2-gram-rounding.md).
- [Exact Gram witness and certificate](gram-psd-certificate.md).
- [CBF source-provenance investigation](../infra/cbf-exact-coefficient-provenance.md).
- [Gram focus](../focus/focus-captain-ahab-gram-rounding.md).
