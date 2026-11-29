"""Advisory structure classifier for MISDP formulations.

``classify(ir) -> Structure`` inspects a parsed formulation (``cbf.MISDPInstance``) and reports
*mathematical* predicates with witnesses.  It never names an instance family and is **advisory only**: a result may guide a
heuristic or a backend choice, but nothing here is a proof.

Three-valued results
    * pattern checks use ``status`` in {"verified", "not_matched", "unknown"}: ``verified`` = the combinatorial pattern was
      matched exactly on the stored data, ``not_matched`` = it was disproved, ``unknown`` = not decided (budget exhausted,
      lazy part not computed, or only floating-point evidence).
    * plain predicates use ``Tri`` strings "true" / "false" / "unknown".
    * A floating-point eigenvalue is a *witness*, never a PSD certificate: ``Monotone.sign`` is non-None only when an exact
      (rational) criterion proves the sign (nonnegative diagonal matrix, 2x2 minors, diagonal dominance); ``Monotone.approx``
      carries the numerical verdict ("psd" up to the relative tolerance ``PSD_REL_TOL`` of the spectral scale, "indefinite"
      when a negative eigenvalue exceeds that tolerance, ...).

Budget (deterministic, no wall clock)
    All work is counted in abstract units: 4 per stored nonzero touched by a structural pass and ``s**3`` for each dense
    eigenvalue problem of order ``s``.  ``DEFAULT_WORK_BUDGET`` (8e8, roughly 1-2 s) bounds one ``classify`` call; at most
    ``SAMPLE_CAP`` coefficient matrices per block are analysed eagerly (deterministic stride sample).  When a step would
    exceed the budget it is skipped, its result is ``unknown`` and ``budget_exhausted`` is set.  Lazy maps (``pair_map``,
    ``monotone``, ``schur.inner_coeff_mineig``, ``schur.pivot_expr``, ``schur.border_expr``) are computed on first call under
    their own cap ``LAZY_WORK_BUDGET`` and cached.  ``setup_seconds`` and ``peak_rss_mb`` are telemetry, excluded from
    ``Structure.to_dict(stable=True)``.
"""
from __future__ import annotations

import math
import resource
import sys
import time
from dataclasses import dataclass, field
from fractions import Fraction
from types import MappingProxyType
from typing import Any, Callable, Dict, Mapping, Optional, Tuple

import numpy as np

DETECTOR_VERSION = "structure-v1"
DEFAULT_WORK_BUDGET = 8.0e8
LAZY_WORK_BUDGET = 6.0e8
STRUCT_UNITS_PER_NNZ = 25.0   # structural pass cost per stored nonzero (calibrated on the largest benchmark blocks)
SAMPLE_CAP = 512
MAX_SUPPORT = 600            # largest principal submatrix handed to a dense eigensolver
MAX_CARD_ROWS = 1024         # card_rows listing cap (the total is always reported)
MAX_OVERLAPS = 32
RANK_REL_TOL = 1e-8
PSD_REL_TOL = 1e-8           # a coefficient matrix with mineig >= -PSD_REL_TOL*scale is 'psd up to tolerance' (never verified)
EXACT_OBJ_MAX = 20000       # largest objective support for the exact rational nonnegativity test
EXACT_PD_MAX = 48           # largest inner block for the exact rational positive-definiteness test
EXACT_PD_UNITS = 200.0       # cost model of the rational LDL (per m**3)
EXACT_DD_MAX = 32            # largest support for the rational diagonal-dominance test
_EPS = float(np.finfo(float).eps)

TRUE, FALSE, UNKNOWN = "true", "false", "unknown"
VERIFIED, NOT_MATCHED = "verified", "not_matched"

LABEL_UNIT_DIAG = "unit_diagonal_pairwise_binary"
LABEL_SCHUR_SINGLE = "schur_epigraph_single_pivot"
LABEL_SCHUR_MULTI = "schur_epigraph_multi_pivot"
LABEL_SHARED_SCHUR = "multi_block_shared_integer_schur"
LABEL_MONOTONE = "psd_monotone_integer_coeffs"


# ------------------------------------------------------------------------------------------------- result types
def _freeze(v):
    """Recursively immutable copy: mappings -> MappingProxyType, sequences -> tuples, arrays -> read-only copies."""
    if isinstance(v, Mapping):
        return MappingProxyType({k: _freeze(x) for k, x in v.items()})
    if isinstance(v, (list, tuple)):
        return tuple(_freeze(x) for x in v)
    if isinstance(v, np.ndarray):
        return _ro(v)
    return v


def _w(**kw) -> Mapping:
    return _freeze(kw)


class _SealedMeta(type):
    """Metaclass of the report classes: once a class is sealed its attributes cannot be rebound or deleted."""

    def __setattr__(cls, name, value):
        if cls.__dict__.get("_sealed_"):
            raise TypeError(f"{cls.__name__} is sealed")
        type.__setattr__(cls, name, value)

    def __delattr__(cls, name):
        if cls.__dict__.get("_sealed_"):
            raise TypeError(f"{cls.__name__} is sealed")
        type.__delattr__(cls, name)


class _Rec(metaclass=_SealedMeta):
    __slots__ = ()


def _data(cls):
    """Frozen slotted dataclass whose ``__init__`` cannot be re-entered on an initialised instance."""
    cls = dataclass(frozen=True, slots=True)(cls)
    orig, first = cls.__init__, next(iter(cls.__dataclass_fields__))

    def __init__(self, *a, **k):
        if hasattr(self, first):
            raise TypeError(f"{type(self).__name__} is already initialised")
        orig(self, *a, **k)

    type.__setattr__(cls, "__init__", __init__)
    type.__setattr__(cls, "_sealed_", True)
    return cls


class Lazy(_Rec):
    """A cached zero-argument computation: ``lazy()`` runs it once.  Closed: no rebinding, no re-initialisation."""
    __slots__ = ("_fn", "_val", "_done", "_init")

    def __init__(self, fn: Callable[[], Any]):
        if hasattr(self, "_init"):
            raise TypeError("Lazy is already initialised")
        for k, v in (("_fn", fn), ("_val", None), ("_done", False), ("_init", True)):
            object.__setattr__(self, k, v)

    def __setattr__(self, name, value):
        raise TypeError("Lazy is read-only")

    def __delattr__(self, name):
        raise TypeError("Lazy is read-only")

    def __call__(self):
        if not self._done:
            val = self._fn()
            object.__setattr__(self, "_val", val)
            object.__setattr__(self, "_done", True)
            object.__setattr__(self, "_fn", None)
        return self._val

    def __repr__(self):
        return "Lazy(computed)" if self._done else "Lazy(pending)"


type.__setattr__(Lazy, "_sealed_", True)


@_data
class Check(_Rec):
    status: str                      # verified | not_matched | unknown
    witness: Mapping = field(default_factory=lambda: _w())


@_data
class Pattern(_Rec):
    label: str
    status: str
    block: Optional[int]
    witness: Mapping = field(default_factory=lambda: _w())
    tol: Optional[float] = None


@_data
class A0Info(_Rec):
    zero: bool
    diag_const: str                  # Tri: diag(S(y)) independent of y
    diag_value: Optional[float]      # the common diagonal value when all diagonal entries are equal and constant


@_data
class Monotone(_Rec):
    """Sign information of one coefficient matrix A_i.  ``sign`` is +1 / -1 only when proved exactly, else None."""
    sign: Optional[int]
    approx: str                      # psd | nsd | zero | indefinite | unknown  (floating point, up to the error bound)
    mineig: Optional[float]
    maxeig: Optional[float]
    rank: Optional[int]
    support: int


@_data
class PairMap(_Rec):
    """One row per variable that touches exactly one off-diagonal pair: S[a, b] = S[b, a] = offset + coef * y[var]."""
    var: np.ndarray
    a: np.ndarray
    b: np.ndarray
    offset: np.ndarray
    coef: np.ndarray


@_data
class SchurInfo(_Rec):
    pivot_indices: Tuple[int, ...]
    pivot_vars: np.ndarray
    pivot_coefs: Tuple[float, ...]
    pivot_var_free: str              # Tri: every pivot variable has both CBF bounds infinite
    border_nnz: int
    inner_dim: int
    inner_vars: np.ndarray
    inner_A0_mineig_witness: Optional[float]
    inner_coeff_mineig_summary: Mapping   # sampled: min / max eigenvalue over vars, n_indefinite, computed, of
    nonsingularity: str              # Tri; "true" only with A0_inner PD and verified-PSD nonnegative coefficients
    pivot_expr: Lazy                 # -> {pivot: (const, vars, coefs)}
    border_expr: Lazy                # -> {pivot: (inner_idx, const_values)}   (constants only; no variable in the border)
    inner_coeff_mineig: Lazy         # -> {var: (mineig, maxeig)} over all inner vars (capped by LAZY_WORK_BUDGET)


@_data
class BlockStructure(_Rec):
    index: int
    dim: int
    A0: A0Info
    unit_diagonal: Check
    entry_single_var: Check
    pair_map_status: str             # consistency only; transitivity of a pair map is NOT implied
    pair_map: Lazy                   # -> PairMap | None
    diag_only_vars: np.ndarray
    offdiag_vars: np.ndarray
    schur: Optional[SchurInfo]
    monotone_summary: Mapping
    monotone: Lazy                   # -> {var: Monotone} (all coefficient vars, capped by LAZY_WORK_BUDGET)
    rank_profile: Mapping            # sampled, approximate, never to be used for pruning


@_data
class ObjectiveInfo(_Rec):
    sense: str
    offset: float                    # MIN-space constant
    support: np.ndarray
    support_integer_only: str        # Tri
    nonneg: str                      # Tri: "true" only when a finite box lower bound >= 0 proves it, else "unknown"
    integral_predicate: str          # Tri: integer variables, integer coefficients and offset
    epigraph_var: Optional[int]      # the single continuous objective variable, if the objective is exactly one variable


@_data
class BoundsInfo(_Rec):
    free_cols: np.ndarray            # both CBF bounds infinite
    finite_lower: np.ndarray         # effective lower bound finite after singleton-row tightening
    finite_upper: np.ndarray
    eff_l: np.ndarray
    eff_u: np.ndarray


@_data
class CardRow(_Rec):
    row: int
    vars: np.ndarray
    weights: np.ndarray
    sense: str                       # le | ge | eq | range
    lo: float
    hi: float
    unit_weights: bool               # all |weight| equal
    binary_domain: str               # Tri: all variables integer with effective domain inside [0, 1]
    overlaps: Tuple[int, ...]        # other listed cardinality rows sharing a variable (capped)


@_data
class RowsInfo(_Rec):
    card_rows: Tuple[CardRow, ...]
    card_rows_total: Optional[int]   # None = row discovery was interrupted by the budget (incomplete, unknown)
    card_rows_truncated: bool
    equality_rows: np.ndarray        # row ids (stable: the row index of ``inst.B``)
    singleton_rows: int
    overlaps_complete: bool = True   # False if the (capped) overlap sets were cut short by the budget


@_data
class CouplingInfo(_Rec):
    vars_shared_across_blocks: np.ndarray


@_data
class Structure(_Rec):
    detector_version: str
    budget_exhausted: bool
    work_used: float
    work_budget: float
    n: int
    n_int: int
    objective: ObjectiveInfo
    bounds: BoundsInfo
    rows: RowsInfo
    coupling: CouplingInfo
    blocks: Tuple[BlockStructure, ...]
    patterns: Tuple[Pattern, ...]
    setup_seconds: float = 0.0       # telemetry
    peak_rss_mb: float = 0.0         # telemetry (process peak)
    error: Optional[str] = None      # set by ``classify_safe`` if the classifier itself failed (advisory data is absent)

    def pattern(self, label: str, block: Optional[int] = None) -> Optional[Pattern]:
        for p in self.patterns:
            if p.label == label and (block is None or p.block == block):
                return p
        return None

    def to_dict(self, stable: bool = True) -> dict:
        """Plain JSON-able summary (lazy maps are summarised, never forced).  ``stable`` drops the telemetry fields."""
        d = {
            "detector_version": self.detector_version, "budget_exhausted": self.budget_exhausted,
            "work_used": self.work_used, "work_budget": self.work_budget, "n": self.n, "n_int": self.n_int,
            "objective": _plain(self.objective), "bounds": _plain(self.bounds), "rows": _plain(self.rows),
            "coupling": _plain(self.coupling), "blocks": [_plain_block(b) for b in self.blocks],
            "patterns": [_plain(p) for p in self.patterns], "error": self.error,
        }
        if not stable:
            d["setup_seconds"] = self.setup_seconds
            d["peak_rss_mb"] = self.peak_rss_mb
        return d


def _plain(o: Any) -> Any:
    if isinstance(o, Lazy):
        return "lazy:computed" if o._done else "lazy:pending"
    if isinstance(o, np.ndarray):
        return [_plain(x) for x in o.tolist()]
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.floating,)):
        return _plain(float(o))
    if isinstance(o, Mapping):
        return {str(k): _plain(v) for k, v in o.items()}
    if isinstance(o, (tuple, list)):
        return [_plain(v) for v in o]
    if hasattr(o, "__dataclass_fields__"):
        return {k: _plain(getattr(o, k)) for k in o.__dataclass_fields__}
    if isinstance(o, float) and not math.isfinite(o):
        return str(o)
    return o


def _plain_block(b: BlockStructure) -> dict:
    return _plain(b)


# ------------------------------------------------------------------------------------------------- budget
class _Budget:
    """Deterministic work counter: ``spend`` refuses (and flags exhaustion) rather than exceeding the total."""
    __slots__ = ("total", "used", "exhausted")

    def __init__(self, total: float):
        self.total, self.used, self.exhausted = float(total), 0.0, False

    def spend(self, units: float) -> bool:
        if self.used + units > self.total:
            self.exhausted = True
            return False
        self.used += units
        return True


def _ro(a) -> np.ndarray:
    """Read-only copy whose write flag cannot be restored: a view over an immutable ``bytes`` buffer (numpy refuses
    ``setflags(write=True)`` on it and on its base chain).  Object arrays fall back to a plain non-writeable copy."""
    a = np.array(a, copy=True)
    if a.dtype.hasobject:
        a.flags.writeable = False
        return a
    return np.frombuffer(a.tobytes(), dtype=a.dtype).reshape(a.shape)


# ------------------------------------------------------------------------------------------------- exact sign tests
def _exact_sign(M: np.ndarray) -> Optional[int]:
    """+1 / -1 if the symmetric matrix ``M`` is proved PSD / NSD in exact rational arithmetic, else None.  Criteria
    (each sufficient, none necessary): diagonal with a single sign, 2x2 minors, diagonal dominance (support <= 32)."""
    s = M.shape[0]
    if s == 0 or not np.array_equal(M, M.T):
        return None
    d = np.diag(M)
    off = M - np.diag(d)
    if not np.any(off):
        if np.all(d >= 0):
            return 1
        if np.all(d <= 0):
            return -1
        return None
    for sgn in (1, -1):
        Ms = sgn * M
        if s == 2:
            p, q, r = Fraction(float(Ms[0, 0])), Fraction(float(Ms[0, 1])), Fraction(float(Ms[1, 1]))
            if p >= 0 and r >= 0 and p * r >= q * q:
                return sgn
        elif s <= EXACT_DD_MAX:
            ok = True
            for i in range(s):
                di = Fraction(float(Ms[i, i]))
                if di < 0:
                    ok = False
                    break
                if sum((abs(Fraction(float(Ms[i, j]))) for j in range(s) if j != i and Ms[i, j] != 0), Fraction(0)) > di:
                    ok = False
                    break
            if ok:
                return sgn
    return None


def _exact_pd(M: np.ndarray) -> Optional[bool]:
    """True / False if the symmetric ``M`` is proved positive definite / not in exact rational arithmetic (a diagonal
    matrix, or rational LDL^T for order <= EXACT_PD_MAX); None if undecided."""
    m = M.shape[0]
    if m == 0:
        return None
    d = np.diag(M)
    if not np.any(M - np.diag(d)):
        return bool(np.all(d > 0))
    if m > EXACT_PD_MAX or not np.array_equal(M, M.T):
        return None
    A = [[Fraction(float(M[i, j])) for j in range(m)] for i in range(m)]
    for i in range(m):
        piv = A[i][i]
        if piv <= 0:
            return False
        for j in range(i + 1, m):
            if A[j][i] != 0:
                f = A[j][i] / piv
                for k in range(i + 1, m):
                    A[j][k] -= f * A[i][k]
    return True


def _support_entries(H, var: int, dim: int):
    """Sparse entries (a, b, vals) of column ``var`` of the csc ``H`` and its sorted support indices R (no dense array)."""
    s, e = H.indptr[var], H.indptr[var + 1]
    ab = H.indices[s:e].astype(np.int64)
    vals = H.data[s:e]
    keep = vals != 0
    ab, vals = ab[keep], vals[keep]
    a, b = np.divmod(ab, dim)
    return a, b, vals, np.unique(np.concatenate([a, b]))


def _dense_support(a, b, vals, R) -> np.ndarray:
    ia, ib = np.searchsorted(R, a), np.searchsorted(R, b)
    M = np.zeros((R.size, R.size))
    M[ia, ib] = vals
    return 0.5 * (M + M.T)


def _spectrum(H, var: int, dim: int, budget: _Budget) -> Optional[Monotone]:
    """Floating-point spectrum plus exact sign of one coefficient matrix; None when the budget refuses (-> unknown)."""
    s, e = H.indptr[var], H.indptr[var + 1]
    if e - s == 0:
        return Monotone(None, "zero", 0.0, 0.0, 0, 0)
    a, b, vals, R = _support_entries(H, var, dim)
    sz = R.size
    if sz == 0:
        return Monotone(None, "zero", 0.0, 0.0, 0, 0)
    if sz > MAX_SUPPORT or not budget.spend(float(sz) ** 3 + 4.0 * (e - s)):      # before any dense allocation
        return None
    M = _dense_support(a, b, vals, R)
    w = np.linalg.eigvalsh(M)
    scale = float(np.max(np.abs(w)))
    err = max(64.0 * sz * _EPS, PSD_REL_TOL) * scale     # data-rounding tolerance (>> eigensolver error)
    lo, hi = float(w[0]), float(w[-1])
    rank = int(np.sum(np.abs(w) > RANK_REL_TOL * scale)) if scale > 0 else 0
    if scale == 0 or (lo >= -err and hi <= err):
        approx = "zero"
    elif lo >= -err:
        approx = "psd"
    elif hi <= err:
        approx = "nsd"
    else:
        approx = "indefinite"
    sign = _exact_sign(M) if approx in ("psd", "nsd") and sz <= MAX_SUPPORT else None
    return Monotone(sign, approx, lo, hi, rank, int(sz))


def _sample(vars_: np.ndarray, cap: int) -> np.ndarray:
    if vars_.size <= cap:
        return vars_
    step = -(-vars_.size // cap)
    return vars_[::step]


# ------------------------------------------------------------------------------------------------- rows / objective
def _div_out(num: float, a: float, up: bool) -> float:
    """num / a rounded outward (up or down) when the quotient is inexact, so derived bounds never cut off a feasible value."""
    q = num / a
    if math.isfinite(num) and math.isfinite(a) and not math.isfinite(q):
        # overflow of a finite quotient: saturate OUTWARD (down -> at most +max, up -> at least -max)
        big = sys.float_info.max
        if q > 0 and not up:
            return big
        if q < 0 and up:
            return -big
        return q
    if math.isfinite(q) and Fraction(q) * Fraction(a) != Fraction(num):
        q = math.nextafter(q, math.inf if up else -math.inf)
    return q


def _effective_bounds(inst) -> Tuple[np.ndarray, np.ndarray, int]:
    """Variable bounds tightened by single-variable rows (one pass; integer variables rounded inward)."""
    l, u = np.array(inst.l, float), np.array(inst.u, float)
    B = inst.B.tocsr()
    nn = np.diff(B.indptr)
    single = np.flatnonzero(nn == 1)
    for r in single:
        k = B.indptr[r]
        j, a = int(B.indices[k]), float(B.data[k])
        if a == 0.0:
            continue
        lo, hi = float(inst.b_lo[r]), float(inst.b_hi[r])
        vl = _div_out(lo if a > 0 else hi, a, up=False)
        vu = _div_out(hi if a > 0 else lo, a, up=True)
        if vl > l[j]:
            l[j] = vl
        if vu < u[j]:
            u[j] = vu
    isint = inst.is_int
    li, ui = isint & np.isfinite(l), isint & np.isfinite(u)
    l[li] = np.ceil(l[li] - 1e-9)
    u[ui] = np.floor(u[ui] + 1e-9)
    return l, u, int(single.size)


def _objective(inst, eff_l, eff_u) -> ObjectiveInfo:
    c = np.asarray(inst.c, float)
    supp = np.flatnonzero(c)
    isint = inst.is_int
    int_only = TRUE if (supp.size and np.all(isint[supp])) else (FALSE if supp.size else TRUE)
    d = float(inst.d)
    integral = TRUE if (np.all(isint[supp]) and np.all(c[supp] == np.round(c[supp])) and d == round(d)) else FALSE
    nonneg = UNKNOWN                                  # exact (rational) lower bound of c^T y + d over the effective box
    if supp.size <= EXACT_OBJ_MAX:
        lo, bounded = Fraction(d), True
        for j in supp:
            edge = eff_l[j] if c[j] > 0 else eff_u[j]
            if not math.isfinite(edge):
                bounded = False
                break
            lo += Fraction(float(c[j])) * Fraction(float(edge))
        nonneg = TRUE if (bounded and lo >= 0) else UNKNOWN
    epi = int(supp[0]) if (supp.size == 1 and not isint[supp[0]]) else None
    return ObjectiveInfo(sense=str(inst.sense), offset=d, support=_ro(supp), support_integer_only=int_only,
                         nonneg=nonneg, integral_predicate=integral, epigraph_var=epi)


def _rows(inst, eff_l, eff_u, n_single, budget: _Budget) -> RowsInfo:
    B = inst.B.tocsr()
    nn = np.diff(B.indptr)
    eq = np.flatnonzero((inst.b_lo == inst.b_hi) & np.isfinite(inst.b_lo))
    isint = inst.is_int
    cand = np.flatnonzero(nn >= 2)
    keep = []
    complete = True
    for r in cand:
        if not budget.spend(float(nn[r])):
            complete = False                          # discovery interrupted: the total below is unknown
            break
        s, e = B.indptr[r], B.indptr[r + 1]
        if np.all(isint[B.indices[s:e]]):
            keep.append(int(r))
    total = len(keep) if complete else None
    listed = keep[:MAX_CARD_ROWS]
    by_var: Dict[int, list] = {}
    for r in listed:
        for j in B.indices[B.indptr[r]:B.indptr[r + 1]]:
            by_var.setdefault(int(j), []).append(r)
    out = []
    ov_complete = True
    for r in listed:
        s, e = B.indptr[r], B.indptr[r + 1]
        vs, ws = B.indices[s:e], B.data[s:e]
        lo, hi = float(inst.b_lo[r]), float(inst.b_hi[r])
        fl, fh = math.isfinite(lo), math.isfinite(hi)
        sense = "eq" if (fl and fh and lo == hi) else "range" if (fl and fh) else "ge" if fl else "le"
        ov = set()                                    # incremental, charged and capped at MAX_OVERLAPS
        for j in vs:
            if len(ov) >= MAX_OVERLAPS:
                break
            lst = by_var.get(int(j), ())
            if not budget.spend(float(len(lst))):
                ov_complete = False
                break
            for o in lst:
                if o != r:
                    ov.add(o)
                    if len(ov) >= MAX_OVERLAPS:
                        break
        ov = sorted(ov)
        el, eu = eff_l[vs], eff_u[vs]
        if np.all(el >= 0) and np.all(eu <= 1):
            bd = TRUE
        elif np.any((np.isfinite(el) & (el < 0)) | (np.isfinite(eu) & (eu > 1))):
            bd = FALSE
        else:
            bd = UNKNOWN
        out.append(CardRow(row=r, vars=_ro(vs), weights=_ro(ws), sense=sense, lo=lo, hi=hi,
                           unit_weights=bool(np.all(np.abs(ws) == abs(ws[0]))), binary_domain=bd, overlaps=tuple(ov)))
    return RowsInfo(card_rows=tuple(out), card_rows_total=total,
                    card_rows_truncated=(not complete) or len(keep) > len(listed),
                    equality_rows=_ro(eq), singleton_rows=n_single, overlaps_complete=ov_complete)


# ------------------------------------------------------------------------------------------------- block analysis
def _unknown_block(k: int, blk, reason: str) -> BlockStructure:
    chk = Check(UNKNOWN, _w(reason=reason))
    empty = _ro(np.zeros(0, dtype=np.int64))
    return BlockStructure(index=k, dim=int(blk.dim), A0=A0Info(not np.any(blk.A0), UNKNOWN, None), unit_diagonal=chk,
                          entry_single_var=chk, pair_map_status=UNKNOWN, pair_map=Lazy(lambda: None),
                          diag_only_vars=empty, offdiag_vars=empty, schur=None,
                          monotone_summary=_w(reason=reason), monotone=Lazy(lambda: MappingProxyType({})),
                          rank_profile=_w(reason=reason))


def _analyse_block(k, blk, inst, eff_l, eff_u, budget: _Budget) -> Tuple[BlockStructure, list]:
    dim, H = int(blk.dim), blk.H
    if not budget.spend(STRUCT_UNITS_PER_NNZ * H.nnz):
        return _unknown_block(k, blk, "budget"), [Pattern(LABEL_UNIT_DIAG, UNKNOWN, k, _w(reason="budget")),
                                                  Pattern(LABEL_SCHUR_SINGLE, UNKNOWN, k, _w(reason="budget")),
                                                  Pattern(LABEL_MONOTONE, UNKNOWN, k, _w(reason="budget"))]
    n = int(H.shape[1])
    coo = H.tocoo()
    nz = coo.data != 0
    ab, var, val = coo.row[nz].astype(np.int64), coo.col[nz].astype(np.int64), coo.data[nz]
    a, b = np.divmod(ab, dim)
    dg = a == b
    A0 = np.asarray(blk.A0)
    on_diag = np.zeros(n, dtype=bool)
    on_diag[var[dg]] = True
    on_off = np.zeros(n, dtype=bool)
    on_off[var[~dg]] = True
    diag_vars, off_vars = np.flatnonzero(on_diag), np.flatnonzero(on_off)
    diag_only = np.flatnonzero(on_diag & ~on_off)
    A0d = np.diag(A0)
    diag_const = TRUE if diag_vars.size == 0 else FALSE
    diag_value = float(A0d[0]) if (diag_vars.size == 0 and dim and np.all(A0d == A0d[0])) else None
    a0info = A0Info(zero=not np.any(A0), diag_const=diag_const, diag_value=diag_value)

    # --- unit diagonal
    if diag_vars.size:
        unit = Check(NOT_MATCHED, _w(reason="variables touch the diagonal", n_diag_vars=int(diag_vars.size)))
    elif dim and np.all(A0d == 1.0):
        unit = Check(VERIFIED, _w(diag_value=1.0, dim=dim))
    else:
        unit = Check(NOT_MATCHED, _w(reason="constant diagonal is not all ones", diag_min=float(A0d.min()) if dim else None,
                                     diag_max=float(A0d.max()) if dim else None))

    # --- single-variable off-diagonal entries and the pair map
    up = a < b
    uv = var[up]
    per_var = np.bincount(uv, minlength=n) if uv.size else np.zeros(n, dtype=np.int64)
    multi = int(np.sum(per_var > 1))
    n_lower = int(np.count_nonzero(a > b))
    sym, pos_unique = None, None                       # decided only when every variable has a single pair (cheap)
    if multi == 0 and not diag_vars.size and uv.size and n_lower != uv.size:
        sym = False
    elif multi == 0 and not diag_vars.size and uv.size:
        ua, ub, uval = a[up], b[up], val[up]
        lo_ = a > b
        lv, la, lb, lval = var[lo_], b[lo_], a[lo_], val[lo_]
        ou = np.lexsort((ub, ua, uv))
        ol = np.lexsort((lb, la, lv))
        sym = bool(np.array_equal(uv[ou], lv[ol]) and np.array_equal(ua[ou], la[ol])
                   and np.array_equal(ub[ou], lb[ol]) and np.array_equal(uval[ou], lval[ol]))
        pos_unique = bool(np.unique(ua * dim + ub).size == uv.size)
    single_ok = bool(sym and pos_unique)
    if single_ok:
        esv = Check(VERIFIED, _w(n_pair_vars=int(uv.size), positions_unique=True, symmetric=True))
    else:
        esv = Check(NOT_MATCHED, _w(n_diag_vars=int(diag_vars.size), symmetric=sym, positions_unique=pos_unique,
                                    n_vars_multi_position=multi, n_offdiag_vars=int(off_vars.size)))
    pair_status = VERIFIED if single_ok else NOT_MATCHED

    def _pair_map():
        if not single_ok:
            return None
        return PairMap(var=_ro(uv[ou]), a=_ro(ua[ou]), b=_ro(ub[ou]), offset=_ro(A0[ua[ou], ub[ou]]), coef=_ro(uval[ou]))


    # --- spectra of a deterministic sample of coefficient matrices
    cvars = np.flatnonzero(on_diag | on_off)
    sample = _sample(cvars, SAMPLE_CAP)
    spec: Dict[int, Optional[Monotone]] = {}
    for j in sample:
        m = _spectrum(H, int(j), dim, budget)
        if m is None:
            break
        spec[int(j)] = m
    isint = inst.is_int

    def _spectra_all(wanted: np.ndarray) -> Dict[int, Monotone]:
        lb_ = _Budget(LAZY_WORK_BUDGET)
        res = {}
        for j in wanted:
            j = int(j)
            m = spec.get(j) or _spectrum(H, j, dim, lb_)
            if m is None:
                break
            res[j] = m
        return res

    complete = len(spec) == cvars.size
    ranks = [m.rank for m in spec.values() if m.rank is not None]
    mins = [m.mineig for m in spec.values() if m.mineig is not None]
    maxs = [m.maxeig for m in spec.values() if m.maxeig is not None]
    hist: Dict[int, int] = {}
    for r in ranks:
        hist[r] = hist.get(r, 0) + 1
    rank_profile = _w(sampled=len(spec), of=int(cvars.size), complete=complete, rank_tol=RANK_REL_TOL,
                      rank_hist=dict(sorted(hist.items())[:64]),
                      rank_min=min(ranks) if ranks else None, rank_max=max(ranks) if ranks else None,
                      mineig_min=min(mins) if mins else None, maxeig_max=max(maxs) if maxs else None,
                      support_max=max((m.support for m in spec.values()), default=None))

    # --- monotone summary over the integer coefficient variables
    ivars = cvars[isint[cvars]]
    chk = [(int(j), spec[int(j)]) for j in ivars if int(j) in spec]
    n_ver = sum(1 for _, m in chk if m.sign is not None)
    n_ind = sum(1 for _, m in chk if m.approx == "indefinite")
    n_apx = sum(1 for _, m in chk if m.approx in ("psd", "nsd", "zero"))
    worst = min(chk, key=lambda t: (t[1].mineig if t[1].mineig is not None else 0.0, t[0]), default=None)
    covered = len(chk) == ivars.size
    mono_summary = _w(integer_vars=int(ivars.size), checked=len(chk), verified_sign=n_ver, approx_semidefinite=n_apx,
                      indefinite=n_ind, min_mineig=None if worst is None else worst[1].mineig,
                      argmin_var=None if worst is None else worst[0])
    monotone = Lazy(lambda: MappingProxyType(_spectra_all(cvars)))

    pats = []
    # --- pattern: unit-diagonal Gram block linked to binaries
    if unit.status == VERIFIED and esv.status == VERIFIED:
        pv = np.flatnonzero(per_var)
        el, eu = eff_l[pv], eff_u[pv]
        ints = bool(np.all(isint[pv]))
        if ints and np.all(el >= 0) and np.all(eu <= 1):
            st = VERIFIED
        elif (not ints) or np.any(np.isfinite(el) & (el < 0)) or np.any(np.isfinite(eu) & (eu > 1)):
            st = NOT_MATCHED
        else:
            st = UNKNOWN
        pats.append(Pattern(LABEL_UNIT_DIAG, st, k, _w(dim=dim, n_pair_vars=int(pv.size), vars_integer=ints,
                                                      vars_effective_domain_in_0_1=bool(np.all(el >= 0) and np.all(eu <= 1)))))
    else:
        pats.append(Pattern(LABEL_UNIT_DIAG, NOT_MATCHED, k, _w(unit_diagonal=unit.status, entry_single_var=esv.status)))

    # --- Schur / epigraph structure
    schur, spat = _schur(k, blk, inst, a, b, var, val, dg, off_vars, cvars, spec, A0, dim, budget, _spectra_all)
    pats.append(spat)

    # --- monotone integer coefficients
    if ivars.size == 0:
        mst, mw = NOT_MATCHED, _w(reason="no integer variable has a coefficient in this block")
    elif n_ind:
        mst, mw = NOT_MATCHED, _w(reason="indefinite coefficient matrix", n_indefinite=n_ind, min_mineig=worst[1].mineig,
                                  argmin_var=worst[0])
    elif covered and n_ver == len(chk):
        mst, mw = VERIFIED, _w(n_integer_vars=int(ivars.size))
    else:
        mst, mw = UNKNOWN, _w(reason="semidefinite only up to floating-point tolerance or not all vars checked",
                              checked=len(chk), of=int(ivars.size), verified_sign=n_ver, approx_semidefinite=n_apx)
    pats.append(Pattern(LABEL_MONOTONE, mst, k, mw, tol=RANK_REL_TOL))

    bs = BlockStructure(index=k, dim=dim, A0=a0info, unit_diagonal=unit, entry_single_var=esv,
                        pair_map_status=pair_status, pair_map=Lazy(_pair_map), diag_only_vars=_ro(diag_only),
                        offdiag_vars=_ro(off_vars), schur=schur, monotone_summary=mono_summary, monotone=monotone,
                        rank_profile=rank_profile)
    return bs, pats


def _schur(k, blk, inst, a, b, var, val, dg, off_vars, cvars, spec, A0, dim, budget, spectra_all):
    n = int(blk.H.shape[1])
    ot = np.zeros(dim, dtype=bool)
    ot[a[~dg]] = True
    ot[b[~dg]] = True
    var_off = np.zeros(n, dtype=bool)
    var_off[var[~dg]] = True
    ad, vd, wd = a[dg], var[dg], val[dg]
    ok = ~ot[ad] & ~var_off[vd]
    mark_ok, mark_bad = np.zeros(dim, dtype=bool), np.zeros(dim, dtype=bool)
    mark_ok[ad[ok]] = True
    mark_bad[ad[~ok]] = True
    cand = np.flatnonzero(mark_ok & ~mark_bad)
    rest = np.setdiff1d(np.arange(dim), cand)
    # a pivot is a candidate (only a diagonal variable entry) whose constant row is coupled to the rest of the block;
    # decoupled candidates are plain diagonal entries and stay in the inner block
    pivots = [int(p) for p in cand if rest.size and np.any(A0[p, rest] != 0)]
    if not pivots and cand.size >= 2:
        # every non-candidate index is absent or uncoupled: candidates coupled only to each other.  Each is tested
        # individually; the objective's single variable decides, otherwise the selection is unresolved
        coupled = [int(p) for p in cand if np.any(A0[p, cand[cand != p]] != 0)]
        c_ = np.flatnonzero(inst.c)
        epi = int(c_[0]) if c_.size == 1 else None
        chosen = [p for p in coupled if epi is not None and set(map(int, vd[ad == p])) == {epi}]
        if chosen:
            pivots = chosen
        elif coupled:
            return None, Pattern(LABEL_SCHUR_SINGLE, UNKNOWN, k, _w(reason="ambiguous pivot selection among coupled "
                                                                          "diagonal candidates", candidates=tuple(coupled)))

    def reject(reason, **kw):
        return None, Pattern(LABEL_SCHUR_SINGLE, NOT_MATCHED, k, _w(reason=reason, **kw))

    if not pivots:
        return reject("no index whose only variable entry is a diagonal entry")
    inner = np.setdiff1d(np.arange(dim), pivots)
    border = {p: A0[inner, p] for p in pivots}
    border_nnz = int(sum(np.count_nonzero(v) for v in border.values()))
    pcoef = {p: [(int(v), float(w)) for v, w in zip(vd[ad == p], wd[ad == p])] for p in pivots}
    if inner.size == 0 or border_nnz == 0:
        return reject("pivot is decoupled from the rest of the block", pivots=tuple(pivots), border_nnz=border_nnz)
    coefs = tuple(c for p in pivots for _, c in pcoef[p])
    if min(coefs) <= 0:
        return reject("non-positive pivot coefficient", pivots=tuple(pivots))
    pvars = np.unique(np.concatenate([[v for v, _ in pcoef[p]] for p in pivots])).astype(np.int64)
    is_piv = np.zeros(dim, dtype=bool)
    is_piv[pivots] = True
    in_pivot_rows = is_piv[a]                       # pivot rows carry only their own diagonal entry
    on_inner = np.zeros(n, dtype=bool)
    on_inner[var[~in_pivot_rows]] = True
    on_piv = np.zeros(n, dtype=bool)
    on_piv[var[in_pivot_rows]] = True
    inner_vars = np.flatnonzero(on_inner)
    is_pv = np.zeros(n, dtype=bool)
    is_pv[pvars] = True
    only_pivot = bool(np.all(is_pv[on_piv]) and not np.any(on_inner & is_pv))
    free = TRUE if bool(np.all(np.isinf(inst.l[pvars]) & np.isinf(inst.u[pvars]))) else FALSE
    # inner A0 spectrum witness
    m = int(inner.size)
    a0w, pd = None, None
    if budget.spend(float(m) ** 3):
        a0w = float(np.linalg.eigvalsh(0.5 * (A0[np.ix_(inner, inner)] + A0[np.ix_(inner, inner)].T))[0])
        if budget.spend(EXACT_PD_UNITS * float(min(m, EXACT_PD_MAX)) ** 3):
            pd = _exact_pd(A0[np.ix_(inner, inner)])
    sp = [spec[int(j)] for j in inner_vars if int(j) in spec]
    mins = [s.mineig for s in sp if s.mineig is not None]
    maxs = [s.maxeig for s in sp if s.maxeig is not None]
    summ = _w(computed=len(sp), of=int(inner_vars.size), min_mineig=min(mins) if mins else None,
              max_maxeig=max(maxs) if maxs else None, n_indefinite=sum(1 for s in sp if s.approx == "indefinite"),
              n_verified_psd=sum(1 for s in sp if s.sign == 1))
    all_psd = bool(inner_vars.size) and len(sp) == inner_vars.size and all(s.sign == 1 for s in sp) and \
        bool(np.all(inst.l[inner_vars] >= 0))
    nonsing = TRUE if (pd is True and all_psd) else UNKNOWN          # a float eigenvalue alone never verifies
    single = len(pivots) == 1
    label = LABEL_SCHUR_SINGLE if single else LABEL_SCHUR_MULTI

    def pivot_expr():
        return MappingProxyType({p: (float(A0[p, p]), tuple(v for v, _ in pcoef[p]), tuple(c for _, c in pcoef[p]))
                                 for p in pivots})

    def border_expr():
        return MappingProxyType({p: (_ro(inner), _ro(border[p])) for p in pivots})

    def inner_coeff():
        res = spectra_all(inner_vars)
        return MappingProxyType({j: (m_.mineig, m_.maxeig) for j, m_ in res.items()})

    info = SchurInfo(pivot_indices=tuple(pivots), pivot_vars=_ro(pvars), pivot_coefs=coefs, pivot_var_free=free,
                     border_nnz=border_nnz, inner_dim=m, inner_vars=_ro(inner_vars), inner_A0_mineig_witness=a0w,
                     inner_coeff_mineig_summary=summ, nonsingularity=nonsing, pivot_expr=Lazy(pivot_expr),
                     border_expr=Lazy(border_expr), inner_coeff_mineig=Lazy(inner_coeff))
    return info, Pattern(label, VERIFIED, k, _w(pivots=tuple(pivots), pivot_vars=tuple(int(v) for v in pvars),
                                                pivot_var_free=free, border_nnz=border_nnz, inner_dim=m,
                                                pivot_vars_touch_only_pivot_entries=only_pivot))


def _coupling_and_shared(inst, per_block_vars) -> CouplingInfo:
    if len(per_block_vars) < 2:
        return CouplingInfo(_ro(np.zeros(0, dtype=np.int64)))
    cnt = np.zeros(inst.n, dtype=np.int64)
    for v in per_block_vars:
        cnt[v] += 1
    return CouplingInfo(_ro(np.flatnonzero(cnt >= 2)))


# ------------------------------------------------------------------------------------------------- entry points
def classify(ir, work_budget: float = DEFAULT_WORK_BUDGET) -> Structure:
    """Classify the formulation ``ir`` (a ``cbf.MISDPInstance``).  Deterministic; ``work_budget`` bounds the work in
    abstract units (see the module docstring).  Advisory only."""
    t0 = time.perf_counter()
    budget = _Budget(work_budget)
    eff_l, eff_u, n_single = _effective_bounds(ir)
    raw_free = np.flatnonzero(np.isinf(ir.l) & np.isinf(ir.u))
    bounds = BoundsInfo(free_cols=_ro(raw_free), finite_lower=_ro(np.flatnonzero(np.isfinite(eff_l))),
                        finite_upper=_ro(np.flatnonzero(np.isfinite(eff_u))), eff_l=_ro(eff_l), eff_u=_ro(eff_u))
    obj = _objective(ir, eff_l, eff_u)
    rows = _rows(ir, eff_l, eff_u, n_single, budget)
    blocks, pats, bvars = [], [], []
    for k, blk in enumerate(ir.blocks):
        bs, p = _analyse_block(k, blk, ir, eff_l, eff_u, budget)
        blocks.append(bs)
        pats.extend(p)
        bvars.append(np.flatnonzero(np.diff(blk.H.indptr) > 0))
    coupling = _coupling_and_shared(ir, bvars)
    sch = [bs for bs in blocks if bs.schur is not None]
    if len(sch) >= 2:
        ints = ir.is_int
        sets = [set(map(int, bs.schur.inner_vars[ints[bs.schur.inner_vars]])) for bs in sch]
        shared = set.intersection(*sets) if sets else set()
        pats.append(Pattern(LABEL_SHARED_SCHUR, VERIFIED if shared else NOT_MATCHED, None,
                            _w(blocks=tuple(bs.index for bs in sch), n_shared_integer_vars=len(shared))))
    return Structure(detector_version=DETECTOR_VERSION, budget_exhausted=budget.exhausted, work_used=budget.used,
                     work_budget=float(work_budget), n=int(ir.n), n_int=int(np.asarray(ir.int_idx).size), objective=obj,
                     bounds=bounds, rows=rows, coupling=coupling, blocks=tuple(blocks), patterns=tuple(pats),
                     setup_seconds=time.perf_counter() - t0,
                     peak_rss_mb=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0)


def classify_safe(ir, work_budget: float = DEFAULT_WORK_BUDGET) -> Structure:
    """``classify`` that never raises: a classifier failure yields an empty ``Structure`` with ``error`` set (the
    detector is advisory, so its failure must not fail an instance load)."""
    try:
        return classify(ir, work_budget)
    except Exception as exc:                                    # noqa: BLE001 - advisory component, fail open
        e = _ro(np.zeros(0, dtype=np.int64))
        return Structure(detector_version=DETECTOR_VERSION, budget_exhausted=True, work_used=0.0,
                         work_budget=float(work_budget), n=int(ir.n), n_int=int(np.asarray(ir.int_idx).size),
                         objective=ObjectiveInfo(str(ir.sense), float(ir.d), e, UNKNOWN, UNKNOWN, UNKNOWN, None),
                         bounds=BoundsInfo(e, e, e, _ro(np.zeros(0)), _ro(np.zeros(0))),
                         rows=RowsInfo((), 0, False, e, 0), coupling=CouplingInfo(e), blocks=(), patterns=(),
                         error=f"{type(exc).__name__}: {exc}"[:200])
