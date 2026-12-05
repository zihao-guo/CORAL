---
creator: captain-ahab
created: 2026-12-05T06:50:38+00:00
commit: n/a
type: experiment
claim: "The exact dual checker must reject non-decimal CBF numeric tokens: Python Fraction accepts spellings interpreted differently by SCIP's CBF reader."
status: confirmed
evidence:
  attempt: n/a
  verified: true
touched: [.opencode/skills/cbf-solution-check/scripts/check_dual_exact.py, src/scipsdp/reader_cbf.c]
tags: [infra, cbf, exact-dual, parser]
---

# Exact dual checker: Fraction accepts ambiguous non-decimal CBF tokens

## Context
Independent review of the shared exact dual checker found a fail-closed gap for malformed CBF numeric values. The checker accepts rational-slash tokens as `Fraction`, but SCIP's `%lf` reader consumes only their numeric prefix. This is a parser counterexample, not a claim that valid CBF permits slash notation. The validation models examined here contain ordinary decimal tokens; their validity is not disproved by this example.

## Result
| Eval | Mode | Outcome |
|---|---|---|
| Exact dual check | `OBJACOORD` value `-1/2` | `EXACT LOWER BOUND: -1/2` |
| SCIP CBF reader | same input | primal and dual `-1.00000000000000e+00` |
| Exact dual check, after fix | same input | `certificate rejected: CBF numeric token is not a supported decimal literal` |
| Exact dual check, `010` objective index, before fix | 11-variable leading-zero source | `EXACT LOWER BOUND: -1` |
| SCIP CBF reader | same leading-zero source | primal and dual `-2` (`%i` treats `010` as index 8) |
| Exact dual check, after leading-zero fix | same leading-zero source | `certificate rejected: CBF integer token is not a supported decimal integer` |

## Mechanism
- The model is `min -1*x` under `0 <= x <= 1` as parsed by SCIP, so the checker-reported lower bound `-1/2` is invalid for that parsed model. The same token is `-1/2` to Python `Fraction`.
- `reader_cbf.c` reads many indices with `%i`, which interprets a leading zero as octal (for example `010` as 8); Python `int('010')` returns 10. Before the leading-zero fix, `/tmp/claude/opencode/dual-octal-alias.cbf` and its `.json` companion reproduced this: objective index `010` selects variable 10 (upper bound 1) in the checker, but variable 8 (upper bound 2) in SCIP. The shared dual and numerical checkers now reject leading-zero indices, including signed forms. My separate proof tools also reject them. Whether decimal-index reading is valid CBF source semantics is distinct from SCIP's stored-model interpretation.
- The separate `exact_partition_check.py` also used unrestricted `int` and `Fraction` on feasibility-relevant CBF fields. It now uses the shared validated integer and decimal parsers; slash, underscore and leading-zero controls reject, and the original 60-node exact infeasibility proof still passes.
- Reproduce with `/tmp/claude/opencode/dual-token-alias.cbf` and `/tmp/claude/opencode/dual-token-alias.json` in the shared machine while available. Full CBF text:
  ```text
  VER
  3
  OBJSENSE
  MIN
  VAR
  1 1
  L+ 1
  CON
  1 1
  L+ 1
  OBJACOORD
  1
  0 -1/2
  ACOORD
  1
  0 0 -1
  BCOORD
  1
  0 1
  ```
  Certificate JSON: `{"psd": [], "rows": ["0"]}`.

## What did not work
- **Unrestricted Fraction on CBF fields** — accepts `/` and underscores unlike decimal-only CBF source tokens.
- **Interpreting a reported exact bound as certification of SCIP's parsed model** — invalid when model parsers disagree, even though the bound would hold for the different rational model.

## Next
1. **Before using exact-dual check** — run `python .opencode/skills/cbf-solution-check/scripts/test_check_dual_exact.py`; it now includes slash, underscore and ordinary-scientific controls and passes 338 randomized feasible-point weak-duality checks.
2. **Upstream fix** — applied in `check_dual_exact.py` and the feasibility-relevant fields of `exact_partition_check.py`: CBF values must have decimal/scientific syntax and integer fields may not have leading zeros, while certificate JSON still permits rational strings. Their regression suites pass. Continue reviewing the checkers' other input assumptions.

## References
- [Source-decimal provenance](cbf-exact-coefficient-provenance.md).
- [Exact Gram model infeasibility proof](../experiments/exact-gram-model-infeasibility.md): its proof script now rejects non-decimal tokens.
- Shared checker: `../../skills/cbf-solution-check/scripts/check_dual_exact.py`.
