"""PSD legality of a point, exactly as SCIP-SDP's constraint handler decides it (cons_sdp.c), and its variable locks.

``lam_min(blk, y)``  the minimum eigenvalue (dense LAPACK) of the symmetrised block assembled at ``y`` with every coordinate
                     that is zero in SCIP's sense (|y_i| <= numerics/epsilon) left out, as ``computeFullSdpMatrix`` does; NaN
                     when there is no number (non-finite point or matrix, eigensolver failure).
``check(blocks, y, feastol)``  ``PsdCheck(ok, lam_min)``: legal iff every block has lam_min >= -feastol (NaN is illegal).
``violated(lams, feastol)``  the indices of the blocks of a ``lam_min`` tuple that are not legal: the one place of that rule.
``lock_signs(blk)``  per support column the locks of ``consLockSdp``: +1 up-lock (A_i has a negative eigenvalue: increasing
                     y_i can destroy PSD-ness), -1 down-lock (a positive eigenvalue), 0 both.
``HANDLER``, ``cons_name(k)``  the name of the constraint handler of the blocks and of the constraint of block k (``psd_handler`` creates them, ``model`` fingerprints them).
"""
from __future__ import annotations

import math
import weakref
from collections import OrderedDict
from typing import NamedTuple, Tuple

import numpy as np

HANDLER = "sea_psd"
EPSILON = 1e-9          # numerics/epsilon (SCIP's default; the protocol pins it): the zero threshold, not an acceptance tolerance
_CACHE: "OrderedDict[tuple, float]" = OrderedDict()    # (weak reference to the block, bytes of y) -> lam_min; at most _CACHE_SIZE entries
_CACHE_SIZE = 64


class PsdCheck(NamedTuple):
    ok: bool
    lam_min: Tuple[float, ...]          # per block


def cons_name(k: int) -> str:
    return f"psd{k}"


def lam_min(blk, y) -> float:
    y = np.asarray(y, dtype=np.float64)
    key = (weakref.ref(blk), y.tobytes())     # the block object itself: a reference that died never equals a new block (an id can be reused)
    hit = _CACHE.get(key)
    if hit is not None:
        _CACHE.move_to_end(key)
        return hit
    value = math.nan
    if np.all(np.isfinite(y)):
        with np.errstate(all="ignore"):
            S = blk.A0 + (blk.H @ np.where(np.abs(y) <= EPSILON, 0.0, y)).reshape(blk.dim, blk.dim)
            if np.all(np.isfinite(S)):
                try:
                    value = float(np.linalg.eigvalsh(0.5 * (S + S.T))[0])
                except (np.linalg.LinAlgError, ValueError):
                    pass
    value = value if math.isfinite(value) else math.nan
    _CACHE[key] = value
    if len(_CACHE) > _CACHE_SIZE:
        _CACHE.popitem(last=False)
    return value


def violated(lams, feastol: float) -> list:
    return [k for k, lm in enumerate(lams) if not lm >= -feastol]


def check(blocks, y, feastol: float) -> PsdCheck:
    lams = tuple(lam_min(b, y) for b in blocks)
    return PsdCheck(not violated(lams, feastol), lams)


def lock_signs(blk) -> dict:
    """{column: +1 | -1 | 0} for the support of ``blk`` (cons_sdp.c consLockSdp; SCIPisNegative / SCIPisPositive = beyond
    epsilon).  The eigenvalues of A_i are those of its principal submatrix on the touched rows, plus zeros (which change neither test)."""
    out = {}
    n = blk.dim
    H = blk.H
    for j in blk.support:
        rows = H.indices[H.indptr[j]:H.indptr[j + 1]]
        vals = H.data[H.indptr[j]:H.indptr[j + 1]]
        rr, cc = np.divmod(rows, n)
        touched = np.unique(np.concatenate([rr, cc]))
        pos = {int(t): k for k, t in enumerate(touched)}
        A = np.zeros((touched.size, touched.size))
        for r, c, v in zip(rr, cc, vals):
            A[pos[r], pos[c]] += v
        w = np.linalg.eigvalsh(0.5 * (A + A.T))
        up, down = w[0] < -EPSILON, w[-1] > EPSILON
        if up or down:
            out[int(j)] = 0 if (up and down) else (1 if up else -1)
    return out
