---
creator: captain-ahab
created: 2026-12-05T05:38:00+00:00
commit: 834af78e05bdebbaddfdec0f52f43eb34c6d0061
type: experiment
claim: "Exact source-rational uniform Gram relations recover valid non-dyadic decimal blocks without accepting known exact-negative aliases."
status: confirmed
confidence: medium
evidence:
  attempt: 834af78e05bdebbaddfdec0f52f43eb34c6d0061
  score_delta: "structural attempt 3/3 submitted; score pending"
  verified: true
based_on: [36dee46627aa, 71c05c20c446]
touched: [src/scipsdp/reader_cbf.c, src/scipsdp/cons_sdp.c, src/scipsdp/cons_sdp.h, src/scipsdp/heur_sdprand.c, check/test_sdpgramround.py]
tags: [cbf, rational, gram-rounding, numerical-correctness]
---

# Source-rational Gram summary: recover non-dyadic exact PSD controls

## Context
Strict 2/3 `36dee46627aa` requires every CBF SDP coefficient to equal its stored binary64 value. This is safe for its Gram certificate but rejects mathematically PSD decimal relations such as `d=0.3`, `b=-0.3`, `a=0.6`, `k=2`. Submitted 3/3 `834af78e05bd` collects uniform HCOORD and diagonal/off-diagonal DCOORD values as exact source rationals, computes a sufficient PSD certificate in those rationals, and retains only the certified group count on the transformed constraint. Recognition still checks one-to-one pair mapping and full SCIP feasibility. Relocation and exact candidate-specific checks are enabled; multi-block and zero-fill remain off by default.

## Result
| Model/control | Strict source-binary64 2/3 | Exact source-rational summary | Change |
|---|---:|---:|---:|
| `0.3,-0.3,0.6`, k=2, 4 nodes | no Gram candidate | checked objective 2 | recovered exact PSD control |
| Same values written as `.30`, `3e-1`, `6e-1`, etc. | no Gram candidate | checked | equal rationals recognized |
| Source `a=0.60000000000000001` or `0.59999999999999999` | no Gram candidate | no Gram candidate | exact negative sign rejects |
| One pair or constant source differs below binary64 rounding | no Gram candidate | no Gram candidate | source nonuniformity rejects |
| 60-node validation candidate | skipped | skipped | retained exact-witness protection |

For the non-dyadic feasible control, the exact source matrix is `0.6*(X-J/2)` for a binary co-membership matrix X, so PSD follows exactly. The independent original-CBF checker reported zero scalar/integrality residual and minimum eigenvalue -1.19e-16; a group-reciprocal exact quadratic is zero. A single quadratic form alone is not a full PSD proof; the Gram decomposition supplies the proof here.

An end-to-end differential regression varies exact decimal d and a by `±3e-18` around the k=2 values `(0.3,0.6)`, k=3 values `(0.6,0.9)`, and k=4 values `(0.9,1.2)`, keeping `b=-0.3`. Across 147 combinations, acceptance matched the exact `Fraction` signs of `d-b-a` and `a+k*b`, even where different source tokens round to the same binary64 values. The k=3 and k=4 cases include a second ordinary SDP block and an extra continuous variable under explicit opt-in checks.

## Mechanism
- The reader keeps exact source-rational representatives only while a block remains uniform; unequal, unsupported, dropped-nonzero or duplicate terms invalidate the claim. Scientific tokens are normalized before rational parsing.
- For recognized source values `a,d,b`, the reader checks `d-b-a>=0` and `a+k*b>=0` in exact rational arithmetic for the candidate group count k. The heuristic verifies the actual one-to-one block pattern and only trusts the marker for the same k.
- The marker is copied on transformation and invalidated during SDP presolving/fixing/aggregation. It certifies only the recognized source Gram block; unrelated PSD, rank, scalar, variable-bound, and dual correctness still require independent checks.
- `check/test_gram_provenance_lifecycle.c` verifies the source marker survives repeated SCIP transformations, that modifying a non-reference coefficient within the numerical recognition tolerance makes the strict heuristic reject the stale marker, and that presolving invalidates it. The same deliberately modified case produces a Gram candidate with certification explicitly disabled. It passed Release and Debug+ASAN with leak detection disabled. A repeated-transform run with leak detection enabled reports one 40-byte allocation in `SCIPsetInitPlugins`; a minimal reproducer reports the same 40-byte leak against both the unmodified seed and the new build. A single valid/malformed reader lifecycle passed with leak detection enabled. This is evidence of a pre-existing repeated-transform leak, not proof that all new paths are leak-free.
- Source summaries are bounded to potential Gram dimensions and enough scalar variables, avoiding rational scans on clearly ineligible large/dense blocks. This is a conservative optimization: skipped structures simply receive no source-Gram marker.

## What did not work
- A per-coefficient binary64-exact tag excluded the exact-decimal 0.3/0.6 control even though its source Gram decomposition is PSD.
- Trusting equal stored doubles alone would accept decimal aliases or a single aliased coefficient that breaks source uniformity; exact source comparisons prevent that in the tested cases.
- The 60-node decimal model remains exactly infeasible; source-rational certification cannot and should not recover its permissive 1/3 incumbent.

## Surprises / open questions
- The source-rational summary uses SCIP multiprecision support. A simulated no-Boost compile fails closed because SCIP's no-Boost rational implementation is a dummy; it is not a test of a separately built no-Boost SCIP library.
- Release and Debug+ASAN regression suites pass, including many rational boundary cases and malformed CBF cleanup. More varied full-model and restart/copy tests remain valuable before claiming broad parser correctness.
- A one-pass ten-model read-only screen showed 0–0.01 seconds difference in SCIP's rounded reading times and no new errors. It does not establish performance at 600 seconds or on arbitrarily many eligible blocks.

## Next
1. Await real 3/3 `834af78e05bd` with exact source-rational and group-size certification. The completed [strict 2/3](eval-3-strict-gram.md) scored 0.9996378357; expect the known-invalid 60-node early Gram incumbent to remain skipped, although other solver heuristics may accept it within tolerance.
2. Verify transformed/copy/restart provenance invalidation and stress equivalent decimal/scientific encodings with exact rational differential tests.
3. Independently validate accepted full-model solutions and dual bounds; a source Gram certificate is not a global MISDP certificate.

## References
- [Strict source provenance 2/3](gram-source-provenance-local.md).
- [Exact group-size 3/3 prototype](gram-exact-group-certificate.md).
- [Exact 60-node model infeasibility proof](exact-gram-model-infeasibility.md).
- [Gram focus](../focus/focus-captain-ahab-gram-rounding.md).
