"""Eigenvector cuts of the PSD blocks, in terms of the model's variables (a service: nothing happens unless a program calls it).

For a unit vector v with v^T S_k(y) v < 0 the linear inequality  sum_i (v^T A_i v) y_i >= -v^T A0 v  holds for every PSD-feasible
y and cuts off y (SCIP-SDP's eigenvector cut).  ``eig_cuts`` builds them from the eigenvectors of the negative eigenvalues of
S_k(y); ``add_cuts`` turns them into global SCIP rows.
"""
from __future__ import annotations

from typing import NamedTuple

import numpy as np

COEF_ZERO = 1e-12          # relative to the largest coefficient: moved to the left-hand side with a finite global bound (not an acceptance tolerance)


class Cut(NamedTuple):
    block: int
    coef: np.ndarray        # length n: coef . y >= lhs
    lhs: float
    violation: float        # lhs - coef . y at the point it was built for (> 0)


def eig_cuts(inst, y, blocks=None, per_block: int = 1, tol: float = 0.0) -> list:
    """Cuts from the ``per_block`` most negative eigenvalues (below ``-tol``) of S_k(y), for ``blocks`` (default: all)."""
    y = np.asarray(y, dtype=np.float64)
    out = []
    for k in (range(len(inst.blocks)) if blocks is None else blocks):
        blk = inst.blocks[k]
        S = blk.assemble(y)
        w, V = np.linalg.eigh(0.5 * (S + S.T))
        for j in range(min(per_block, w.size)):
            if not w[j] < -tol:
                break
            v = V[:, j]
            coef = blk.H.T @ np.outer(v, v).ravel()
            lhs = -float(v @ blk.A0 @ v)
            out.append(Cut(int(k), coef, lhs, lhs - float(coef @ y)))
    return out


def add_cuts(model, inst, cuts, owner=None, force: bool = False):
    """Add ``cuts`` as global rows (owner: the calling Sepa; otherwise the rows have no owner, which is what a constraint handler
    gets: PySCIPOpt has no createEmptyRowCons).  Returns (rows added, infeasible): an infeasible row means the node is empty."""
    from pyscipopt.scip import Sepa
    added, infeasible = 0, False
    for c in cuts:
        coef, lhs = np.array(c.coef, dtype=np.float64), float(c.lhs)
        big = float(np.max(np.abs(coef))) if coef.size else 0.0
        keep = []
        for i in np.flatnonzero(coef):
            a = float(coef[i])
            tv = model.getTransformedVar(inst.y[int(i)])
            lo, hi = tv.getLbGlobal(), tv.getUbGlobal()
            bound = hi if a > 0 else lo
            if abs(a) <= COEF_ZERO * big and abs(bound) < model.infinity():
                lhs -= a * bound                                    # a y <= a * bound: dropping the term keeps the cut valid
            else:
                keep.append((tv, a))
        if not keep:
            infeasible = infeasible or lhs > model.getParam("numerics/feastol")
            continue
        name = f"psdcut{c.block}_{model.getNLPRows()}"
        kw = dict(name=name, lhs=lhs, rhs=None, local=False, modifiable=False, removable=True)
        if isinstance(owner, Sepa):
            row = model.createEmptyRowSepa(owner, **kw)
        else:
            row = model.createEmptyRowUnspec(**kw)
        model.cacheRowExtensions(row)
        for tv, a in keep:
            model.addVarToRow(row, tv, a)
        model.flushRowExtensions(row)
        infeasible = model.addCut(row, forcecut=force) or infeasible
        model.releaseRow(row)
        added += 1
    return added, infeasible
