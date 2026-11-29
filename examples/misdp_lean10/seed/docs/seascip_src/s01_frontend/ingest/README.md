# ingest

Reads an instance (CBF) and, for the research front end, classifies its structure. Nothing here is imported eagerly (`__init__.py` has no
imports); consumers import the modules they need.

- `cbf.py`: the CBF reader. `parse_cbf(path, name=None, allow_duplicates=False, kinds=frozenset({"psd_block"})) -> MISDPInstance`
  (`parse_cbf_stream` reads any iterable of lines; `CBFError` for malformed or unsupported input). `MISDPInstance` holds `name`, `sense`, `c`, `d`
  (always minimisation: negated for MAX), `l`, `u`, `int_idx`, the rows `b_lo <= B y <= b_hi`, `blocks` (`PSDBlock`: `S(y) = A0 + sum y_i A_i`, `dim`,
  dense `A0`, `H` stacking `vec(A_i)` as CSC columns) and `objects`. Supported: VAR / CON with the cones L+, L-, L=, F; INT; PSDCON; OBJSENSE;
  OBJACOORD, OBJBCOORD, ACOORD, BCOORD, HCOORD, DCOORD. PSDVAR, FCOORD and OBJFCOORD are rejected; Q, QR and EXP cones are accepted only if their IR
  kind is in `kinds`.
- `ir.py`, `objects.py`: the constraint-object representation that `cbf.py` fills into `MISDPInstance.objects` (`ConeObject`, `AffineCone`,
  `QuadraticData`, the kind names, `objects_of`).
- `structure.py`: `classify(ir) -> Structure` and `classify_safe`, an **advisory** report in mathematical labels only (never family names).
  `Structure` has `objective`, `bounds`, `rows` (cardinality rows with `binary_domain`), `coupling`, per-block `BlockStructure` (`unit_diagonal`,
  `entry_single_var`, lazy `pair_map`, `schur`, `monotone`, `rank_profile`) and `patterns` (`unit_diagonal_pairwise_binary`,
  `schur_epigraph_single_pivot`, `schur_epigraph_multi_pivot`, `multi_block_shared_integer_schur`, `psd_monotone_integer_coeffs`).
  Results are tri-state: a pattern is `verified`, `not_matched` or `unknown`, a predicate `true`, `false` or `unknown`. A floating-point
  eigenvalue is a witness, never a PSD proof: `Monotone.sign` is set only by an exact rational test. The work is counted in abstract units
  (`DEFAULT_WORK_BUDGET`, `STRUCT_UNITS_PER_NNZ` per stored nonzero in the structural pass, `s**3` per dense eigenproblem, at most `SAMPLE_CAP`
  coefficient matrices per block); an exhausted budget yields `unknown` and `budget_exhausted`; lazy maps have their own cap
  (`LAZY_WORK_BUDGET`). `classify_safe` never raises (a failure leaves `error` set).

Who uses it:

- `cbf.py`: the runtime (`s02_solver/instance/misdp.py`, the MISDP problem type), the research digests
  (`s01_frontend/research/workflows/digest.py`, `events.py`) and `scripts/build_data.py`.
- `structure.py`: `s01_frontend/research/workflows/events.py` calls `classify_safe` for the instances of the evolution set; `digest.structure_class`
  turns the verified pattern labels into the class that replaces the family name in the research prompts. The runtime does not import it, a program
  does not see it, and nothing here is used for pruning or bounds.
