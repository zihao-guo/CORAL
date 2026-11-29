"""Exact acceptance of an MISDP point: does it lie in the feasible set ``Feas`` that the lower-bound kernel proves bounds for?

The float test ``sea_plugin.misdp.problem_descriptor.feasible`` accepts a point in float64, and rounding can hide a violation (cancellation: y = (2^54, 1, 2^54) gives
the row activity y0 - y1 - y2 = 0.0 where the exact value is -1).  ``certify(data, y, tol, zero)`` decides, in exact arithmetic, whether
an accepted point really lies in ``Feas`` (the tolerance constants below are the kernel's: ``Core.lean``):

  bounds, rows  l - beta(l) <= y <= u + beta(u) and the same for the row sides, ``beta(b) = tolB max(1, |b|)``, exact Fractions of the
                float64 data and of y (no error term);
  integrality   |y_i - z| <= tolI for the nearest integer z;
  PSD block k   M = sym(S(y)) + sigma_k I is positive semidefinite, with S(y) = A0 + sum y_i A_i assembled EXACTLY at y itself (no zeroing of
                small coordinates: ``Feas`` speaks about y).  Fast path, a certificate by exact residual: N = M - delta I (delta = sigma_k / 4,
                else a power of two below half the smallest eigenvalue estimate) is factored in floats, N ~ L L'.  The residual E = N - L L'
                is computed EXACTLY (integer arithmetic) and its largest absolute row sum e bounds its spectral norm (E is symmetric).  If
                e <= delta then M = L L' + E + delta I >= (delta - e) I >= 0: the assembly and the factorisation errors are covered, with
                no constant from the literature.  When Cholesky breaks down or e > delta, the exact test ``positive_semidefinite`` (fraction-free
                elimination) decides, within the time budget.

The constants (``tolerances``, ``beta``, ``block_slacks``) are the kernel's, written once here; the lower-bound package
(``s03_evolve/lb/individual_gate.py``) imports them from this module.

Verdict ``certified`` (the point lies in ``Feas``), ``outside`` (an item is violated, conclusive) or ``unverified`` (the exact PSD test did
not finish in the time budget: no verdict).  The caller treats ``outside`` and ``unverified`` alike: the point counts for nothing.  A certified
verdict carries the EXACT objective ``c.y + d`` of the point (a Fraction in the minimisation space) and ``float_above`` of it, the value a
record may report as its primal bound: an upper bound is never understated.

Input contract (one rule: nothing that is not exactly a finite binary64 value is ever judged as if it were; it never yields ``certified``).  ``tol`` and ``zero`` must
be exact finite binary64 values (a Fraction, Decimal or int that ``float()`` would change, 2^-1100, NaN, an infinity: ``ValueError``), ``0 <= tol < 1``, ``zero >= 0``;
the data must be finite binary64 numbers, tested on the objects given (a Python int beyond 2^53 in a list is refused, not rounded); a lower bound or lower row side may also
be -inf and an upper one +inf (an absent side); NaN anywhere, or an infinity where a finite value is needed or of the wrong sign (+inf as a lower bound), is a ``ValueError``:
the CBF reader never produces them.  The POINT is a verdict, not an error: a wrong shape or a non-finite coordinate is ``outside`` (as
before), a finite coordinate that is not exactly a binary64 value (a Python int beyond 2^53, a Fraction or Decimal that is not a float) is ``unverified`` with the
coordinate named, because rounding it to a float would judge another point.  The binary64 points the child writes, and the data of the CBF reader, are judged as before.

Preconditions (enforced, ``ValueError``): ``tol`` and ``zero`` are exact binary64 values (dyadic rationals: the exact assembly of M counts
bits), and the arrays of ``data`` are not changed while a call runs (the exact norm sums of a block are cached per block, keyed by a hash of its
coefficients, so a changed block is recomputed).  The time budget is soft: it is checked between columns of the assembly, between row blocks
of the integer product and between elimination steps; the norm sums of a block (once per block: up to about 8 s for a block of dimension 367
with 15.7 million entries), the exact linear part, the conversion of the dense ``A0``, one row block of the product and one elimination step are
not interrupted (worst overrun observed, warm: 0.2 s on a block of dimension 367 with a budget of 1 ms; 0.07 s at dimension 220).  No conversion of a
rational to a float can raise: diagnostics use ``_num`` and ``_ratio``.
"""
from __future__ import annotations

import hashlib
import math
import numbers
import sys
import time
import weakref
from collections import OrderedDict
from dataclasses import dataclass, field
from fractions import Fraction
from typing import List, Optional, Tuple

import numpy as np

INFLATE = Fraction(1) + Fraction(1, 1 << 20)      # 1 + 2^-20 (Core.lean ``inflate``): covers the rounding of the solver's float tests
SECONDS = 60.0                                    # wall time of the PSD part of one call
_TWO53 = 9007199254740992.0


class _Timeout(Exception):
    """The time budget ran out inside a PSD block."""


@dataclass
class Verdict:
    status: str                                   # "certified" | "outside" | "unverified"
    item: str = ""                                # the first failing item, in words ("" if certified)
    seconds: float = 0.0
    blocks: List[dict] = field(default_factory=list)      # per PSD block: dim, route, e_over_delta (fast path), seconds
    objective: Optional[Fraction] = None          # c.y + d of the point, exactly (minimisation space); only when certified

    @property
    def primal(self) -> Optional[float]:
        """The objective rounded UP to a float (the primal value a valid record reports), None without one or if no finite float is above it."""
        if self.objective is None:
            return None
        up = float_above(self.objective)
        return up if math.isfinite(up) else None

    def to_dict(self) -> dict:
        return {"status": self.status, "item": self.item, "seconds": round(self.seconds, 3), "blocks": self.blocks,
                "objective": None if self.objective is None else f"{self.objective.numerator}/{self.objective.denominator}",
                "primal": self.primal}


# ------------------------------------------------------------------------------------------------------------ the kernel's constants

def frac(x) -> Fraction:
    """The exact value of a ``Fraction`` (itself) / ``int`` / float64 (any ``numbers.Rational`` is taken exactly: the writer of the instance text uses this function too)."""
    if isinstance(x, Fraction):
        return x
    if isinstance(x, numbers.Rational):
        return Fraction(int(x.numerator), int(x.denominator))
    x = float(x)
    if not math.isfinite(x):
        raise ValueError(f"non-finite value {x!r}")
    return Fraction(*x.as_integer_ratio())


def float_above(q: Fraction) -> float:
    """The smallest float >= q (``inf`` if q is above every finite float)."""
    try:
        f = float(q)
    except OverflowError:
        return math.inf if q > 0 else -sys.float_info.max
    return math.nextafter(f, math.inf) if Fraction(f) < q else f


def _num(q) -> str:
    """A short text of a rational; never raises (``float`` overflows above 1.8e308)."""
    try:
        return repr(float(q))
    except OverflowError:
        return ("-" if q < 0 else "") + ">1.8e308"


def _ratio(a: int, b: int) -> float:
    """``a / b`` for positive integers, ``inf`` if it overflows (a diagnostic, never an error)."""
    try:
        return a / b
    except OverflowError:
        return math.inf


def float_or_inf(q) -> float:
    """A rational as a float; beyond the float range ``+-inf``, never an exception (``lean_bridge`` refuses such a number by reason ``nonfinite``)."""
    try:
        return float(q)
    except OverflowError:
        return math.inf if q > 0 else -math.inf


def _exact(x):
    """The exact value of a number as a Fraction (a float at its own value; an int, a Fraction, a Decimal, a numpy scalar of any width), or None for what is no
    number or not finite (NaN, an infinity)."""
    try:
        if isinstance(x, Fraction):
            return x
        if isinstance(x, (int, np.integer)):
            return Fraction(int(x))
        if hasattr(x, "as_integer_ratio") and not isinstance(x, (str, bytes)):          # float, numpy floats, Decimal: raises for NaN and infinities
            n, d = x.as_integer_ratio()
            return Fraction(int(n), int(d))
    except (ValueError, TypeError, ArithmeticError):                      # (``OverflowError`` is an ``ArithmeticError``)
        return None
    return None


def _binary64(x):
    """``float(x)`` when ``x`` IS a finite binary64 value (the number it names is exactly that float), else None."""
    q = _exact(x)
    if q is None:
        return None
    f = float_or_inf(q)
    return f if math.isfinite(f) and Fraction(f) == q else None


def _checked_float(x, name: str) -> float:
    """``x`` as a float, which it must be exactly (``ValueError`` otherwise: the exact assembly of M counts the bits of a float)."""
    f = _binary64(x)
    if f is None:
        raise ValueError(f"{name} must be an exact finite binary64 value, got {x!r}")
    return f


def _array_problem(a, name: str, inf: str) -> str:
    """"" when ``a`` holds only finite binary64 values (``inf``: "-" also allows -inf, as a lower bound or side; "+" also allows +inf, as an upper one), else what is wrong.
    ``a`` is examined as it was GIVEN: an ndarray by its dtype, anything else value by value (a Python int beyond 2^53 in a list is not turned into a float first)."""
    allowed = {"-": (-math.inf,), "+": (math.inf,)}.get(inf, ())
    if isinstance(a, np.ndarray):
        if a.dtype.kind == "b":
            return ""
        if a.dtype.kind in "iu":
            if a.dtype.itemsize >= 8 and a.size and (np.abs(a.astype(object)).max() > (1 << 53)):
                return f"{name} holds an integer that binary64 would change"
            return ""
        if a.dtype.kind == "f" and a.dtype.itemsize <= 8:
            if np.isnan(a).any():
                return f"{name} holds a NaN"
            bad = np.isinf(a)
            for v in allowed:
                bad &= a != v
            return f"{name} holds an infinity that is not allowed there" if bad.any() else ""
        items = a.ravel().tolist()
    else:
        try:
            items = list(a.ravel().tolist()) if hasattr(a, "ravel") else list(a)
        except TypeError:
            return f"{name} is not an array of numbers"
    for v in items:
        if isinstance(v, float) and v in allowed:
            continue
        if _binary64(v) is None:
            return f"{name} holds a value that is not a finite binary64 number{' (or the infinity allowed there)' if allowed else ''}: {v!r}"
    return ""


def _data_problem(data) -> str:
    """What is wrong with the numbers of ``data`` for the exact check (NaN, an infinity where it is not allowed, or a value that is not a binary64 number), tested on the objects
    ``data`` holds, before anything is converted; or "".  Lower bounds and lower row sides may be -inf, upper ones +inf (an absent side), nothing else is infinite."""
    checks = [(data.c, "c", ""), (data.l, "l", "-"), (data.u, "u", "+"), (data.b_lo, "b_lo", "-"), (data.b_hi, "b_hi", "+"), (data.B.data, "B", "")]
    for blk in data.blocks:
        checks += [(blk.A0, "A0", ""), (blk.H.data, "H", "")]
    for a, name, inf in checks:
        why = _array_problem(a, name, inf)
        if why:
            return why
    if _binary64(data.d) is None:
        return f"d is not a finite binary64 number: {data.d!r}"
    return ""


def _point(y, n: int):
    """``(array, "", "")`` for a point that is a vector of ``n`` finite binary64 values, ``(None, status, item)`` otherwise: ``outside`` for a wrong shape or a non-finite
    coordinate, ``unverified`` for a finite coordinate that is not exactly a binary64 value (the check would judge another point)."""
    if isinstance(y, np.ndarray) and y.dtype == np.float64:
        if y.shape != (n,) or not np.all(np.isfinite(y)):
            return None, "outside", "the point is not a finite vector with one value per variable"
        return y, "", ""
    try:
        raw = y.ravel().tolist() if isinstance(y, np.ndarray) else list(y)
    except TypeError:
        return None, "outside", "the point is not a finite vector with one value per variable"
    if len(raw) != n:
        return None, "outside", "the point is not a finite vector with one value per variable"
    vals, bad = [], None
    for i, v in enumerate(raw):
        q = _exact(v)
        if q is None:
            return None, "outside", "the point is not a finite vector with one value per variable"
        f = _binary64(q)
        if f is None and bad is None:
            bad = i
        vals.append(f)
    if bad is not None:
        return None, "unverified", f"coordinate {bad} is not an exact binary64 value ({raw[bad]!r}): it cannot be judged without rounding it to another point"
    return np.array(vals, dtype=np.float64), "", ""


def int_mask(n: int, idx) -> np.ndarray:
    """The Boolean vector of length ``n`` that is True at the indices ``idx``: which variables are integer (the CBF reader and the writer of the instance text share it)."""
    m = np.zeros(n, dtype=bool)
    m[idx] = True
    return m


def tolerances(tol) -> Tuple[Fraction, Fraction]:
    """``(tolB, tolI)`` of the kernel: ``tol / (1 - tol) * (1 + 2^-20)`` for bounds and rows, ``tol * (1 + 2^-20)`` for integrality."""
    t = frac(tol)
    if not 0 <= t < 1:
        raise ValueError(f"the tolerance must satisfy 0 <= tol < 1, got {tol!r}")
    return t / (1 - t) * INFLATE, t * INFLATE


def beta(tol_b, b) -> Fraction:
    """``beta(b) = tolB * max(1, |b|)``: the kernel's slack of a bound or a row side ``b``."""
    return frac(tol_b) * max(Fraction(1), abs(frac(b)))


def side(tol_b, q: Fraction, lower: bool) -> Fraction:
    """The kernel's side of the exact bound or row side ``q``: ``q - beta(q)`` for a lower side, ``q + beta(q)`` for an upper one."""
    w = beta(tol_b, q)
    return q - w if lower else q + w


def _mantexp(x: np.ndarray):
    """float64 array -> (m, e) int64 arrays with x = m * 2^e exactly (m = 0 for 0; |m| < 2^53)."""
    mant, ex = np.frexp(x)
    return (mant * _TWO53).astype(np.int64), ex.astype(np.int64) - 53


def _group_max(keys: np.ndarray, w: np.ndarray):
    """The largest sum of ``w`` (Python ints) over equal ``keys``."""
    order = np.argsort(keys, kind="stable")
    k = keys[order]
    starts = np.flatnonzero(np.concatenate(([True], k[1:] != k[:-1])))
    return max(np.add.reduceat(w[order], starts))


_NORMS: "OrderedDict[weakref.ref, tuple]" = OrderedDict()         # block -> (hash of its coefficients, sum over its support of ||A_i||_inf); 8 blocks


def _support_norm(blk) -> Fraction:
    """``sum_i entNorm(A_i)`` over the support of the block (Core.lean ``entNorm``: the mean of the largest row sum and the largest column
    sum of ``|v|`` over the stored entries, duplicates counted separately), exactly."""
    key = weakref.ref(blk)
    dim = int(blk.dim)
    H = blk.H.tocsc()
    h = hashlib.blake2b(digest_size=16)
    h.update(str(dim).encode())
    for arr in (H.data, H.indices, H.indptr):                       # the sums are valid for these bytes only (about 0.1 s for 15.7 million entries)
        h.update(np.ascontiguousarray(arr).data)
    digest = h.digest()
    hit = _NORMS.get(key)
    if hit is not None and hit[0] == digest:
        _NORMS.move_to_end(key)
        return hit[1]
    total = Fraction(0)
    for j in range(H.shape[1]):
        a, b = H.indptr[j], H.indptr[j + 1]
        if b == a:
            continue
        v = np.asarray(H.data[a:b], dtype=np.float64)
        keep = v != 0
        if not keep.any():
            continue
        idx = np.asarray(H.indices[a:b], dtype=np.int64)[keep]
        m, e = _mantexp(np.abs(v[keep]))
        emin = int(e.min())
        w = np.left_shift(m.astype(object), e - emin)
        total += Fraction(_group_max(idx // dim, w) + _group_max(idx % dim, w), 2) * Fraction(2) ** emin
    _NORMS[key] = (digest, total)
    if len(_NORMS) > 8:
        _NORMS.popitem(last=False)
    return total


def block_slacks(data, tol, zero) -> List[Fraction]:
    """``sigma_k = tol * (1 + 2^-20) + zero * sum over the support of ||A_i||_inf`` for every PSD block (``Block.slack`` of Core.lean)."""
    inflated_tol, z = frac(tol) * INFLATE, frac(zero)      # any exact rationals: the formula of the kernel (the self-test uses 1/3); ``certify`` demands binary64 values itself
    return [inflated_tol + z * _support_norm(blk) for blk in data.blocks]


# ------------------------------------------------------------------------------------------------------------ bounds, rows, integrality

def _linear(data, y: np.ndarray, tol_b: Fraction, tol_i: Fraction) -> str:
    """The first violated bound, integrality or row of the point, in words, or "" (all exact)."""
    Y = [frac(v) for v in y]

    def lo_side(b):
        return side(tol_b, frac(b), True)

    def hi_side(b):
        return side(tol_b, frac(b), False)

    for i in range(data.n):
        if math.isfinite(data.l[i]) and Y[i] < lo_side(data.l[i]):
            return f"variable {i} is below its lower bound: {float(y[i])!r} < {float(data.l[i])!r}"
        if math.isfinite(data.u[i]) and Y[i] > hi_side(data.u[i]):
            return f"variable {i} is above its upper bound: {float(y[i])!r} > {float(data.u[i])!r}"
    for i in np.asarray(data.int_idx, dtype=np.int64).tolist():
        if abs(Y[i] - round(Y[i])) > tol_i:
            return f"variable {i} is not integral: {float(y[i])!r}"
    B = data.B.tocsr()
    for j in range(B.shape[0]):
        a, b = B.indptr[j], B.indptr[j + 1]
        act = sum((frac(v) * Y[i] for i, v in zip(B.indices[a:b], B.data[a:b])), Fraction(0))
        if math.isfinite(data.b_lo[j]) and act < lo_side(data.b_lo[j]):
            return f"row {j} is below its lower side: the exact activity {_num(act)} < {float(data.b_lo[j])!r}"
        if math.isfinite(data.b_hi[j]) and act > hi_side(data.b_hi[j]):
            return f"row {j} is above its upper side: the exact activity {_num(act)} > {float(data.b_hi[j])!r}"
    return ""


# ------------------------------------------------------------------------------------------------------------ exact PSD test

def positive_semidefinite(M: list, deadline: float):
    """True / False / None (out of time): is the symmetric integer matrix ``M`` positive semidefinite?  Exact.

    Elimination on the diagonal pivots (the symmetric permutation chooses the pivot): while a diagonal entry is positive, ``M >= 0`` iff the
    Schur complement of that entry is ``>= 0``.  A negative diagonal entry means ``M`` is not PSD.  When no diagonal entry is positive and
    none negative, the remaining matrix has a zero diagonal and is PSD iff it is zero.  The arithmetic is fraction-free (Bareiss): the stored
    entries are the Schur complement times the product ``prev`` of the pivots so far (positive, so signs and zeros are those of the Schur
    complement); every division is exact."""
    A = [row[:] for row in M]
    active = list(range(len(M)))
    prev = 1
    while active:
        if any(A[i][i] < 0 for i in active):
            return False
        pos = [i for i in active if A[i][i] > 0]
        if not pos:
            return all(A[i][j] == 0 for i in active for j in active)
        if time.time() > deadline and len(active) > 1:
            return None
        k = pos[0]
        piv = A[k][k]
        active.remove(k)
        for x, i in enumerate(active):
            aik, row_i, row_k = A[i][k], A[i], A[k]
            for j in active[x:]:
                v = (row_i[j] * piv - aik * row_k[j]) // prev
                row_i[j] = v
                A[j][i] = v
        prev = piv
    return True


def _check(deadline: float) -> None:
    if time.time() > deadline:
        raise _Timeout()


def _assemble(blk, y: np.ndarray, sigma: Fraction, deadline: float):
    """``(Mint, u)``: ``M = sym(S(y)) + sigma I`` exactly, as the object matrix ``Mint`` of Python ints in units of ``2^u``.  ``S`` is assembled
    exactly at y (``A0`` plus ``y_i`` times every entry of ``A_i``); ``sym(S) = (S + S') / 2`` on the union of the stored coordinates."""
    dim = int(blk.dim)
    A0 = np.asarray(blk.A0, dtype=np.float64)
    nzA0 = A0 != 0
    mA0, eA0 = _mantexp(A0[nzA0])
    H = blk.H.tocsc()
    cols = [i for i in np.flatnonzero(y != 0) if H.indptr[i + 1] > H.indptr[i]]
    my, ey = _mantexp(y)
    q = sigma.denominator.bit_length() - 1                                    # sigma is dyadic: p / 2^q
    emin = min(-q, int(eA0.min())) if eA0.size else -q
    for i in cols:                                                            # pass 1: the smallest exponent of any term
        _check(deadline)
        v = np.asarray(H.data[H.indptr[i]:H.indptr[i + 1]], dtype=np.float64)
        v = v[v != 0]
        if v.size:
            e = int(np.frexp(v)[1].min()) - 53 + int(ey[i])
            emin = min(emin, e)
    S = np.zeros(dim * dim, dtype=object)
    if mA0.size:
        S[np.flatnonzero(nzA0.ravel())] = np.left_shift(mA0.astype(object), eA0 - emin)
    for i in cols:                                                            # pass 2: add y_i A_i, exactly
        _check(deadline)
        a, b = H.indptr[i], H.indptr[i + 1]
        v = np.asarray(H.data[a:b], dtype=np.float64)
        idx = np.asarray(H.indices[a:b], dtype=np.int64)
        keep = v != 0
        v, idx = v[keep], idx[keep]
        if not v.size:
            continue
        mh, eh = _mantexp(v)
        terms = np.left_shift(mh.astype(object) * int(my[i]), eh + int(ey[i]) - emin)
        if np.unique(idx).size == idx.size:
            S[idx] = S[idx] + terms
        else:                                                                 # a coordinate stored twice: add one by one (exact)
            for k, t in zip(idx.tolist(), terms):
                S[k] = S[k] + t
    S = S.reshape(dim, dim)
    sig = sigma.numerator << (-q - emin)                                      # sigma / 2^emin, an integer
    Mint = (S + S.T) * 4                                                      # units 2^(emin - 3): sym(S) = (S + S') / 2 = (S + S') * 4 / 8
    Mint[np.diag_indices(dim)] += 8 * sig
    return Mint, emin - 3


def _to_float(Nint: np.ndarray, u: int) -> Optional[np.ndarray]:
    """``Nint * 2^u`` as a float64 matrix (each entry correctly rounded), or None if an entry is too large for a float."""
    try:
        if u < 0:
            d = 1 << (-u)
            out = np.frompyfunc(lambda v: v / d, 1, 1)(Nint)
        else:
            out = np.frompyfunc(lambda v: float(v << u), 1, 1)(Nint)
    except OverflowError:
        return None
    return out.astype(np.float64)


def _residual_ratio(Mint: np.ndarray, u: int, delta: Fraction, deadline: float):
    """Try the certificate for ``N = M - delta I``: ``(ok, ratio e / delta, float N)``; ``ok`` None when Cholesky broke down (or N is not a
    float matrix).  ``delta`` is dyadic and positive."""
    dim = Mint.shape[0]
    ud = -(delta.denominator.bit_length() - 1)
    un = min(u, ud)
    Nint = np.left_shift(Mint, u - un)
    Nint[np.diag_indices(dim)] -= delta.numerator << (ud - un)
    Nf = _to_float(Nint, un)
    if Nf is None:
        return None, None, None
    _check(deadline)
    try:
        L = np.linalg.cholesky(Nf)
    except np.linalg.LinAlgError:
        return None, None, Nf
    if not np.all(np.isfinite(L)):
        return None, None, Nf
    m, e = _mantexp(L)
    nz = m != 0
    uL = int(e[nz].min())
    Lint = np.left_shift(m.astype(object), np.where(nz, e - uL, 0))
    _check(deadline)
    P = np.empty((dim, dim), dtype=object)                                    # L L', exact, units 2^(2 uL), in row blocks
    step = max(1, 20000 // dim)
    for i in range(0, dim, step):
        _check(deadline)
        P[i:i + step] = np.dot(Lint[i:i + step], Lint.T)
    _check(deadline)
    ue = min(un, 2 * uL)
    E = np.left_shift(Nint, un - ue) - np.left_shift(P, 2 * uL - ue)
    err = max(np.abs(E).sum(axis=1))                                          # the largest absolute row sum: >= the spectral norm of E
    dint = delta.numerator << (ud - ue)
    return err <= dint, _ratio(err, dint), Nf


def _block_status(blk, y: np.ndarray, sigma: Fraction, deadline: float, info: dict) -> bool:
    """True: ``M >= 0`` (certified); False: not PSD.  Raises ``_Timeout``.  ``info`` gets the route and the ratio e / delta."""
    Mint, u = _assemble(blk, y, sigma, deadline)
    dim = int(blk.dim)
    if dim == 1:
        info["route"] = "scalar"
        return Mint[0, 0] >= 0
    delta = sigma / 4
    if delta > 0:
        ok, ratio, Nf = _residual_ratio(Mint, u, delta, deadline)
        info["e_over_delta"] = ratio
        if ok:
            info["route"] = "cholesky"
            return True
        if Nf is not None:                                                     # second try: delta below the smallest eigenvalue estimate
            Mf = Nf + np.eye(dim) * float_or_inf(delta)
            lam = float(np.linalg.eigvalsh(0.5 * (Mf + Mf.T))[0]) if np.all(np.isfinite(Mf)) else math.nan
            if lam > 0 and math.isfinite(lam):
                d2 = Fraction(2) ** (math.floor(math.log2(lam)) - 1)
                if d2 != delta:
                    ok2, ratio2, _ = _residual_ratio(Mint, u, d2, deadline)
                    if ratio2 is not None:
                        info["e_over_delta"] = ratio2
                    if ok2:
                        info["route"] = "cholesky_adaptive"
                        return True
    info["route"] = "exact"
    rows = Mint.tolist()
    g = 0
    for row in rows:
        for x in row:
            g = math.gcd(g, x)
    if g > 1:
        rows = [[x // g for x in row] for row in rows]
    res = positive_semidefinite(rows, deadline)
    if res is None:
        raise _Timeout()
    return res


# ------------------------------------------------------------------------------------------------------------ the call

def objective_exact(data, y) -> Fraction:
    """``c.y + d`` of the floats of the point and of the instance, exactly (minimisation space)."""
    c = np.asarray(data.c, dtype=np.float64)
    return sum((frac(c[i]) * frac(y[i]) for i in np.flatnonzero(c)), frac(data.d))


def certify(data, y, tol, zero, seconds: float = SECONDS) -> Verdict:
    """The verdict on the point ``y`` for the instance ``data`` (a parsed MISDP, minimisation space) with the tolerance ``tol`` and the zero
    threshold ``zero`` of the solver side (both exact binary64 values).  ``seconds`` is the soft wall time of the PSD part (assembly, certificate,
    exact test) of this call.  When certified, ``objective`` is the exact ``c.y + d``."""
    t0 = time.time()
    deadline = t0 + float(seconds)
    tol, zero = _checked_float(tol, "tol"), _checked_float(zero, "zero")
    if zero < 0:
        raise ValueError(f"zero must be >= 0, got {zero!r}")
    why = _data_problem(data)
    if why:
        raise ValueError(f"the data cannot be judged exactly: {why}")
    y, status, item = _point(y, int(data.n))
    if y is None:
        return Verdict(status, item, time.time() - t0)
    tol_b, tol_i = tolerances(tol)
    item = _linear(data, y, tol_b, tol_i)
    if item:
        return Verdict("outside", item, time.time() - t0)
    sigmas = block_slacks(data, tol, zero)
    out, unverified = [], ""
    for k, (blk, sigma) in enumerate(zip(data.blocks, sigmas)):
        tb = time.time()
        info = {"dim": int(blk.dim)}
        try:
            _check(deadline)
            ok = _block_status(blk, y, sigma, deadline, info)
        except _Timeout:
            info["route"] = "timeout"
            out.append({**info, "seconds": round(time.time() - tb, 3)})
            unverified = unverified or f"PSD block {k} (dimension {int(blk.dim)}) was not decided within {float(seconds):g} s"
            continue
        out.append({**info, "seconds": round(time.time() - tb, 3)})
        if not ok:
            return Verdict("outside", f"PSD block {k} (dimension {int(blk.dim)}): sym(S(y)) + sigma I is not positive semidefinite",
                           time.time() - t0, out)
    if unverified:
        return Verdict("unverified", unverified, time.time() - t0, out)
    return Verdict("certified", "", time.time() - t0, out, objective_exact(data, y))
