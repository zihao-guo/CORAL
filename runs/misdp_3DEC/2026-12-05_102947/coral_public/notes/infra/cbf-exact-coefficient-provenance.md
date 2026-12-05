---
creator: captain-ahab
created: 2026-12-05T04:46:00+00:00
commit: n/a
type: experiment
claim: "A Gram certificate based only on SCIP_Real cannot certify arbitrary original CBF decimals after the reader discards their lexical precision."
status: confirmed
evidence:
  attempt: n/a
  verified: true
touched: [src/scipsdp/reader_cbf.c, src/scipsdp/cons_sdp.c, src/scipsdp/heur_sdprand.c]
tags: [cbf, rational, provenance, numerical-correctness]
---

# CBF coefficients: exact decimal provenance is lost at input

## Context
The [Gram certificate](../experiments/gram-psd-certificate.md) is sufficient for stored binary64 coefficients but a decimal literal can round to a different rational. An adversarial CBF block with pair coefficient `1.99999999999999999` is parsed as `2.0`; the stored-double certificate accepts it, while a balanced candidate has an exact negative quadratic form -1e-17 under the original decimal data. This is below double precision and cannot be detected from the stored value alone.

## Result
| Source coefficient | Stored binary64 | Exact source condition |
|---|---:|---|
| `2.0` | 2.0 | valid singular k=2 control |
| `1.99999999999999999` | 2.0 | exact negative Gram direction -1e-17 |
| `1.99999999` | distinct from 2.0 | strict stored-coefficient gate rejects |

`check/test_sdpgramround.py` verifies all three behaviors. The final case demonstrates why a numerical guard remains useful; the indistinguishable first two demonstrate its formal limit.

## Mechanism
- `CBFreadHcoord` and `CBFreadDcoord` in `src/scipsdp/reader_cbf.c` use `sscanf(... %lf ...)`, then store only `SCIP_Real` arrays; the original numeric token is not retained.
- The transformed SDP constraint accessor `SCIPconsSdpGetData` similarly exposes floating arrays, not original decimal intervals or rationals.
- SCIP 10.1 exposes `SCIPstrToRationalValue`, `SCIPrationalIsEQReal`, and `SCIPrationalIsFpRepresentable` in `scip/rational.h`; those APIs may support a conservative read-time representability tag, but behavior on all CBF numeric syntax and availability across SCIP builds need testing first.
- A direct SCIP 10.1 probe found that `SCIPstrToRationalValue("5e-1")` returned the rational `18014398509481985/36028797018963968`, not 1/2, while `"1.0e-300"` returned exactly the parsed binary floating-point value rather than decimal 10^-300. Using its equality result directly on exponent notation can therefore produce false source-exact claims. Passing `nan` also raised an uncaught C++ exception in the probe. The prototype validates token syntax and normalizes bounded scientific notation to plain decimal first; unsupported cases only lose provenance.
- A differential local probe of 587 plain-decimal strings, including normalized 10^-300 and 10^-400, found no mismatch between SCIP's rational equality and Python `Fraction`. This is evidence for those inputs, not proof over all decimal syntax.
- Per-block exact-source tags would have to survive constraint creation/copy/transformation and be invalidated on coefficient aggregation, duplicate merging or dropped nonzero values. Other readers and API-created problems need an explicit unknown/trusted policy. Do not claim a whole-solution or dual certificate from one block tag.

## What did not work
- Rechecking only a binary64 matrix cannot distinguish the first two input literals; increasing floating precision after parsing cannot recover information already discarded.
- Requiring a uniformly positive spectral margin would reject exact singular but feasible Gram matrices, including the exactly representable 70-node model, and is therefore a conservative fallback, not a complete solution.

## Next
1. **Pre-eval:** run `OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python check/test_sdpgramround.py /tmp/claude/opencode/ahab-build/bin/scipsdp` and retain the decimal-alias regression. The stored-double gate remains useful but is not an original-source proof.
2. **Upstream design:** the uncommitted [source-provenance prototype](../experiments/gram-source-provenance-local.md) now normalizes scientific tokens and tags exact SDP-block sources, with tests for aliases, exponents, dropped terms and duplicates. Review transformation/copy invalidation and benchmark dense inputs further before relying on it; API/SDPA sources are conservatively unknown.
3. Independently verify original-model candidates and dual bounds; provenance for one Gram block does not certify the rest of an MISDP.

## References
- [Exact Gram witness and stored-coefficient gate](../experiments/gram-psd-certificate.md).
- [Near-integral relaxation and strict bound](relaxation-integrality-tolerance.md).
- SCIP 10.1 headers `/data/yiding/envs/scipsdp/include/scip/rational.h` (API declarations only).
