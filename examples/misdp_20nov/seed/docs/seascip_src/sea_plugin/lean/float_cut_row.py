"""An exact proved cut  sum_i a_i y_i >= rhs  (Fractions) as a float row that the proved inequality implies.  Pure: no SCIP, no process.

The row is the cut times an exact power of two with every coefficient rounded to the nearest float; the rounding error d_i of a coefficient
(a dropped small coefficient is one more rounding) is paid by lowering the right-hand side over the box, exactly:
    sum a'_i y_i = lam sum a_i y_i + sum d_i y_i >= lam rhs + sum_i min(d_i lo_i, d_i hi_i)  >= b'   (b' rounded down once at the end).
There is no assumption on a variable: a correction that needs a bound the box does not have (lo_i for d_i > 0, hi_i for d_i < 0) is refused
(``free_variable``).  A coefficient that is exactly a float on a free variable (d_i = 0) costs nothing.
Every number of a returned row is finite: a right-hand side below the smallest finite float is refused (``nonfinite``).
A coefficient with ``|a'| <= drop`` is treated as dropped, with the same correction: SCIP's zero test is ``|a| <= epsilon`` and it removes such a
coefficient from a row silently, which would strengthen the row; the caller passes ``drop = 2 * epsilon`` of the SCIP it uses (2 x: margin) and the
row that SCIP stores is compared with the returned one before it is submitted (``misdp.lean_bridge``).
A row with exactly one term is turned by SCIP into a bound change ``rhs / a`` (a float division, rounded to nearest) as soon as it is applied; its
right-hand side is lowered by as many ulps as it takes for that quotient not to be stronger than the exact one.
Evaluation guard (``cond``).  SCIP and the LP solver evaluate  sum a'_j x_j  in binary64.  For |x_j| <= M_j (M_j: the largest absolute FINITE endpoint of the box of
variable j, 0 when it has none) and n kept terms, any order of the additions (and any use of fused multiply-add) gives an error of at most
gamma_{n+1} sum |a'_j| M_j  (Higham, Accuracy and Stability, section 3.1: a computed inner product of n terms is sum a_j x_j (1 + theta_j) with |theta_j| <= gamma_n, one
rounding for the product and at most n - 1 for the additions; one more operation for the side), gamma_m = m u / (1 - m u) <= 2 m u = m 2^-52 for m u <= 1/2, u = 2^-53.
So E = (n + 1) 2^-52 S, S = sum |a'_j| M_j, bounds the error of every evaluation (n < 2^40 is assumed: more terms are refused).  A row whose E is above ``cond`` (an absolute
number: a sixteenth of SCIP's feasibility tolerance) is refused (``ill_conditioned``): at that size cancelling terms of huge magnitude make a sum that is exactly
feasible look infeasible by more than the tolerance (0.5 2^54 + 0.5 - 0.5 2^54 is 0 in binary64, not 0.5).  Otherwise the side is lowered by E (rounded down), so that a point that
satisfies the cut cannot be evaluated below the side.  A row with one term (a bound for SCIP) is also refused when the quotient is larger than ``cond`` 2^52 in magnitude.
What is not covered: in a direction where SCIP's global bound is infinite the size of SCIP's values is not bounded a priori, and the guard knows only the finite endpoints.
The box is binary64 and is used exactly as given: the caller passes endpoints that CONTAIN the exact relaxed endpoints (lo rounded down, hi
rounded up).  Endpoints rounded to nearest could cut off a point of the exact set, and the row would be wrong there.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from fractions import Fraction
from typing import Collection, Mapping, Optional, Sequence, Tuple

from sea_plugin.misdp.primal_certificate import float_above

REASONS = ("trivial", "free_variable", "nonfinite", "ill_conditioned")          # why no row came out
MAX_TERMS = 1 << 40                                           # the evaluation bound below assumes (n + 1) 2^-52 <= 1/2 and more terms than this are refused


@dataclass(frozen=True)
class FloatRow:
    idx: Tuple[int, ...]            # variables of the row (the dropped ones are not in it)
    coef: Tuple[float, ...]         # sum coef_k y[idx_k] >= rhs
    rhs: float
    scale_exp: int                  # the row is 2**scale_exp times the proved cut, outward rounded
    infeasible: bool                # no term left and rhs above the tolerance: the proved cut says the instance has no feasible point
    key: tuple                      # the exact cut (non-zero terms by index, rhs), for de-duplication


def float_below(q: Fraction) -> Optional[float]:
    """The largest finite float <= q; the largest finite float for a q above all of them, None below all of them (never -inf).  ``primal_certificate.float_above`` of ``-q``, negated."""
    above = float_above(-q)
    return None if above == math.inf else (-above if above else 0.0)


def _bound_not_stronger(a: float, b: float) -> Optional[float]:
    """The largest float ``b' <= b`` for which SCIP's bound ``b' / a`` (a float division) is not stronger than the exact ``b / a`` (the row ``a y >= b'`` as
    a bound: ``y >= b' / a`` for a > 0, ``y <= b' / a`` for a < 0; the division is monotone, so a few ulps are enough); None when the quotient is not
    a finite float or a few ulps do not do it."""
    exact = Fraction(b) / Fraction(a)
    for _ in range(64):
        q = b / a
        if not math.isfinite(q):
            return None
        if (Fraction(q) <= exact) if a > 0 else (Fraction(q) >= exact):
            return b
        b = math.nextafter(b, -math.inf)
    return None


def float_row(coef: Mapping[int, Fraction], rhs: Fraction, lo: Sequence[float], hi: Sequence[float], tol: float,
              drop: float = 1e-9, absorb: Collection[int] = (), cond: Optional[float] = None) -> Tuple[Optional[FloatRow], str]:
    """``(row, "")`` or ``(None, reason)`` with reason one of ``REASONS``.  ``lo``/``hi``: the box of every variable (±inf allowed).  ``tol``:
    what an empty row (0 >= rhs) may violate before it is reported infeasible; it must be at least SCIP's own test of an empty row,
    feastol * max(1, |rhs|), or a row that SCIP would accept is reported infeasible.  ``drop``: a scaled coefficient with ``|a'| <= drop`` is
    left out (and paid for like any rounding error).  ``absorb``: variables whose term is left out whatever its size, and paid for over their box in the same
    way (a variable that SCIP replaces by a constant when it builds the row: its term is the box's worst case instead, so SCIP finds the row as planned).
    ``cond``: the evaluation guard of the module docstring (None: no guard and no lowering); it is an absolute error, ``feastol / 16`` for SCIP."""
    terms = sorted((i, a) for i, a in coef.items() if a)
    key = (tuple(terms), rhs)
    exp = 0                                                           # lam = 2**exp puts the largest |a_i| into [0.5, 1)
    if terms:
        big = max(abs(a) for _, a in terms)
        exp = big.denominator.bit_length() - big.numerator.bit_length()
        while big * Fraction(2) ** exp >= 1:
            exp -= 1
    lam = Fraction(2) ** exp
    b, idx, val = lam * rhs, [], []
    for i, a in terms:
        exact = lam * a
        f = float(exact)
        f = 0.0 if abs(f) <= drop or i in absorb else f
        d = Fraction(f) - exact                                       # what the row has too much on y_i
        if d:
            side = float(lo[i] if d > 0 else hi[i])                   # min(d lo, d hi) needs lo for d > 0, hi for d < 0
            if math.isnan(side) or side == (math.inf if d > 0 else -math.inf):
                return None, "nonfinite"
            if math.isinf(side):
                return None, "free_variable"
            b += d * Fraction(side)
        if f:
            idx.append(i)
            val.append(f)
    if cond is not None and idx:
        if len(idx) >= MAX_TERMS:
            return None, "ill_conditioned"
        S = Fraction(0)
        for i, f in zip(idx, val):
            ends = [abs(e) for e in (lo[i], hi[i]) if math.isfinite(e)]
            S += abs(Fraction(f)) * Fraction(max(ends, default=0.0))
        E = Fraction(len(idx) + 1, 1 << 52) * S                      # >= the error of any binary64 evaluation of the activity on the box
        if E > Fraction(cond):
            return None, "ill_conditioned"
        b -= E
    rb = float_below(b)
    if rb is None:
        return None, "nonfinite"
    if len(idx) == 1:                                                 # SCIP applies it as a bound change: quotient rb / a, rounded
        rb = _bound_not_stronger(val[0], rb)
        if rb is None:
            return None, "nonfinite"
        if cond is not None and abs(Fraction(rb / val[0])) > Fraction(cond) * (1 << 52):
            return None, "ill_conditioned"                            # a bound this large has a spacing above the tolerance
    if not idx:
        return (FloatRow((), (), rb, exp, True, key), "") if rb > tol else (None, "trivial")
    return FloatRow(tuple(idx), tuple(val), rb, exp, False, key), ""
