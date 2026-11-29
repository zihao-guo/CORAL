"""The exact text of numbers and the instance text of the Lean process (the trusted writer).

``q(x)``  a number as ``p`` or ``p/q``: a ``Fraction`` / ``int`` as it is, a float as its exact value, never rounded.
``instance_text(data, tol, zero)``  the text with the EXACT rational value of every float64 of ``data`` (``n, c, d, l, u, int_idx, B, b_lo, b_hi, blocks`` with
``dim, A0, H``: a parsed MISDP or the read-only ``Instance`` of the solver stage), and the tolerance of the solver side that the kernel's ``Feas`` is relative to
(``tol``: the feasibility tolerance, ``zero``: the PSD zero threshold; ``0, 0`` = exact semantics).  The Lean line writes it to a file with ``write_instance`` of
``s03_evolve/lb/individual_gate.py``, a run of a frozen individual in ``misdp/lean_bridge.py``.  Format: package/lean/PROTOCOL.md.
Standard library and numpy only.
"""
from __future__ import annotations

import math
from typing import List, Tuple

import numpy as np

from sea_plugin.misdp.primal_certificate import frac, int_mask


def q(x) -> str:
    """Exact text of a number: ``p`` or ``p/q`` (reduced, q > 0).  A ``Fraction`` or ``int`` is sent as it is; a float as its exact
    value (``float.as_integer_ratio``), never rounded."""
    return str(frac(x))


def flat(v) -> list:
    """A sequence (list, tuple, numpy array of floats or of Fractions) as a Python list, without converting exact values to float."""
    if isinstance(v, np.ndarray):
        return v.ravel().tolist()
    return list(v)


def bound_text(x, neg: bool) -> str:
    x = float(x)
    if math.isnan(x):
        raise ValueError("NaN bound")
    if math.isinf(x):
        if (x < 0) != neg:
            raise ValueError("a lower bound of +inf or an upper bound of -inf")
        return "-inf" if neg else "inf"
    return q(x)


def block_entries(blk) -> Tuple[int, list, list]:
    """``(dim, A0 entries, support)`` of a block exactly as the text writes it: entries ``(r, c, float)`` (non-zero), and for every support
    column ``(j, entries of A_j)``."""
    dim = blk.dim
    A0 = blk.A0
    rr, cc = np.nonzero(A0)
    a0 = [(int(r), int(c_), float(A0[r, c_])) for r, c_ in zip(rr, cc)]
    H = blk.H
    hp, hi_, hd = H.indptr, H.indices, H.data
    cols = [j for j in range(H.shape[1]) if hp[j + 1] > hp[j] and np.any(hd[hp[j]:hp[j + 1]] != 0)]
    sup = []
    for j in cols:
        a, b = hp[j], hp[j + 1]
        idx, v = hi_[a:b], hd[a:b]
        order = np.argsort(idx, kind="stable")
        sup.append((j, [(int(idx[k]) // dim, int(idx[k]) % dim, float(v[k])) for k in order if v[k] != 0]))
    return dim, a0, sup


def instance_text(data, tol, zero) -> str:
    """The canonical instance text of ``data`` (a parsed MISDP: ``n, c, d, l, u, int_idx, B, b_lo, b_hi, blocks``) with the tolerance ``tol``
    and the zero threshold ``zero`` of the solver side (exact values of the numbers given; ``0 <= tol < 1``, ``zero >= 0``)."""
    c = data.c
    n = c.size
    tol_t, zero_t = frac(tol), frac(zero)
    if not 0 <= tol_t < 1 or zero_t < 0:
        raise ValueError(f"need 0 <= tol < 1 and zero >= 0, got tol={tol!r} zero={zero!r}")
    out: List[str] = ["sealb-inst 2", f"n {n}", f"d {q(data.d)}", f"tol {tol_t!s} {zero_t!s}"]
    nz = np.flatnonzero(c != 0)
    out.append(f"obj {nz.size}")
    out += [f"{i} {q(c[i])}" for i in nz]
    is_int = int_mask(n, data.int_idx)
    out.append("vars")
    lo, hi = data.l, data.u
    out += [f"{bound_text(lo[i], True)} {bound_text(hi[i], False)} {1 if is_int[i] else 0}" for i in range(n)]
    B = data.B
    indptr, indices, vals = B.indptr, B.indices, B.data
    m = B.shape[0]
    out.append(f"rows {m}")
    b_lo, b_hi = data.b_lo, data.b_hi
    for j in range(m):
        a, b = indptr[j], indptr[j + 1]
        idx, v = indices[a:b], vals[a:b]
        order = np.argsort(idx, kind="stable")
        terms = [(idx[k], v[k]) for k in order if v[k] != 0]
        out.append(f"{bound_text(b_lo[j], True)} {bound_text(b_hi[j], False)} {len(terms)}")
        out += [f"{i} {q(x)}" for i, x in terms]
    out.append(f"blocks {len(data.blocks)}")
    for blk in data.blocks:
        dim, a0, sup = block_entries(blk)
        out.append(f"{dim} {len(a0)} {len(sup)}")
        out += [f"{r} {c_} {q(x)}" for r, c_, x in a0]
        for j, ent in sup:
            out.append(f"{j} {len(ent)}")
            out += [f"{r} {c_} {q(x)}" for r, c_, x in ent]
    out.append("end")
    return "\n".join(out) + "\n"

