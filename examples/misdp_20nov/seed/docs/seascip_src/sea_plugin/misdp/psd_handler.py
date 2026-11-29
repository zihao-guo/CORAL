"""The SCIP side of the PSD legality test of ``psd_checks.py``: the constraint handler ``sea_psd`` and a program's own cuts as global rows.

``sea_psd``: the only definition of a legal solution (the PSD blocks), owned by the plugin.

One constraint ``psd{k}`` per block.  The handler makes no algorithmic choice; it does what SCIP needs so that no illegal point is
accepted and the search cannot get stuck:

  check      every block passes ``psd_checks.check`` (lam_min >= -TOL at the point, SCIP-SDP's float test; the tolerance is the plugin's own, never SCIP's parameter);
  enforce    (LP, pseudo and relaxation solutions) legal -> FEASIBLE; else the unfixed variables of the violated blocks become
             SCIP's external branching candidates, all with the same score, and the result is INFEASIBLE (SCIP's own branching
             rules, or a program's, choose among them); when every such variable is fixed the node is empty for the float test
             and the result is CUTOFF (SCIP-SDP's leaf rule);
  locks      one-sided per variable, as SCIP-SDP's consLockSdp (``psd_checks.lock_signs``).
No separation, propagation or presolving.  Priorities: SCIP-SDP's (check and enforce after integrality).

``add_cuts`` (a service: nothing happens unless a program calls it) takes objects with ``block`` (an int, part of the row name), ``coef`` (length n, instance order) and ``lhs`` (the inequality
``coef . y >= lhs`` must hold for every feasible y: the program's responsibility) and adds them as global removable rows.  The plugin generates
no cuts of its own.
"""
from __future__ import annotations

import math

import numpy as np
from pyscipopt import SCIP_RESULT
from pyscipopt.scip import Conshdlr, Sepa

from sea_plugin import TOL, libscip
from sea_plugin.misdp import psd_checks

PRIORITY = -2000000             # SCIP-SDP's enforcement and check priority (cons_sdp.c)


class SeaPsd(Conshdlr):
    def __init__(self, inst):
        self.blocks, self.y = inst.blocks, inst.y      # ``inst``: the plugin's own copy (``Instance.private``)
        self.locks = [psd_checks.lock_signs(b) for b in self.blocks]
        self.counts = {"enforce_feasible": 0, "enforce_branch": 0, "enforce_cutoff": 0, "check_rejected": 0}

    # ------------------------------------------------------------------ helpers
    def point(self, sol) -> np.ndarray:
        m = self.model
        return np.array([m.getSolVal(sol, v) for v in self.y], dtype=np.float64)

    def violated(self, y) -> list:
        return psd_checks.violated((psd_checks.lam_min(b, y) for b in self.blocks), TOL)

    def enforce(self, sol=None) -> dict:
        y = self.point(sol)
        bad = self.violated(y)
        if not bad:
            self.counts["enforce_feasible"] += 1
            return {"result": SCIP_RESULT.FEASIBLE}
        m = self.model
        scip = libscip.scip_ptr(m)
        eps = m.getParam("numerics/epsilon")
        seen = set()
        for k in bad:
            for i in self.blocks[k].support:
                act, scalar, const = libscip.probvar_sum(scip, m.getTransformedVar(self.y[i]).ptr())
                if not act or scalar == 0.0 or act in seen:
                    continue
                lo, hi = libscip.var_bounds(act)
                if libscip.var_is_integral(act):
                    fixed = math.ceil(lo - TOL) >= math.floor(hi + TOL)
                else:
                    fixed = not (hi - lo > eps)
                if fixed:
                    continue
                seen.add(act)
                val = (y[i] - const) / scalar                 # the active variable's value at the point
                libscip.add_extern_cand(scip, act, min(max(val, lo), hi))
        if not seen:
            self.counts["enforce_cutoff"] += 1
            return {"result": SCIP_RESULT.CUTOFF}
        self.counts["enforce_branch"] += 1
        return {"result": SCIP_RESULT.INFEASIBLE}

    # ------------------------------------------------------------------ SCIP callbacks
    def conscheck(self, constraints, solution, checkintegrality, checklprows, printreason, completely):
        if self.violated(self.point(solution)):
            self.counts["check_rejected"] += 1
            return {"result": SCIP_RESULT.INFEASIBLE}
        return {"result": SCIP_RESULT.FEASIBLE}

    def consenfolp(self, constraints, nusefulconss, solinfeasible):
        return {"result": SCIP_RESULT.FEASIBLE} if solinfeasible else self.enforce()

    def consenfops(self, constraints, nusefulconss, solinfeasible, objinfeasible):
        if objinfeasible:
            return {"result": SCIP_RESULT.DIDNOTRUN}
        return {"result": SCIP_RESULT.FEASIBLE} if solinfeasible else self.enforce()

    def consenforelax(self, solution, constraints, nusefulconss, solinfeasible):
        return {"result": SCIP_RESULT.FEASIBLE} if solinfeasible else self.enforce(solution)

    def conslock(self, constraint, locktype, nlockspos, nlocksneg):
        try:
            m = self.model
            k = int(constraint.name[3:])                            # ``psd_checks.cons_name(k)``
            for i, sign in self.locks[k].items():
                v = self.y[i] if constraint.isOriginal() else m.getTransformedVar(self.y[i])
                down, up = {1: (nlocksneg, nlockspos), -1: (nlockspos, nlocksneg),
                            0: (nlockspos + nlocksneg,) * 2}[sign]
                m.addVarLocksType(v, locktype, down, up)
        except ReferenceError:                                      # model teardown
            pass


def include(model, inst) -> SeaPsd:
    """Include the handler and one constraint per block (the y variables must exist)."""
    h = SeaPsd(inst)
    model.includeConshdlr(h, psd_checks.HANDLER, "PSD blocks of the MISDP (plugin-owned)", enfopriority=PRIORITY,
                          chckpriority=PRIORITY, eagerfreq=-1, maxprerounds=0)
    for k in range(len(inst.blocks)):
        model.addPyCons(model.createCons(h, psd_checks.cons_name(k), initial=False, separate=False, propagate=False))
    return h


COEF_ZERO = 1e-12          # relative to the largest coefficient: moved to the left-hand side with a finite global bound (not an acceptance tolerance)


def new_row(model, owner, name, lhs):
    """An empty global removable row ``lhs <= ...`` for a cut (``Sepa`` owner: the calling separator; otherwise the row has no owner, which is what a constraint handler
    gets: PySCIPOpt has no createEmptyRowCons).  The Lean bridge makes its rows the same way."""
    kw = dict(name=name, lhs=lhs, rhs=None, local=False, modifiable=False, removable=True)
    return model.createEmptyRowSepa(owner, **kw) if isinstance(owner, Sepa) else model.createEmptyRowUnspec(**kw)


def fill_row(model, row, terms) -> None:
    """The ``(transformed variable, coefficient)`` pairs ``terms`` into the new ``row``, as one cached extension."""
    model.cacheRowExtensions(row)
    for tv, a in terms:
        model.addVarToRow(row, tv, a)
    model.flushRowExtensions(row)


def add_cuts(model, inst, cuts, owner, force: bool):
    """Add ``cuts`` as global rows (owner: the calling Sepa; see ``new_row``).  Returns (rows added, infeasible): an infeasible row means the node is empty."""
    added, infeasible = 0, False
    for c in cuts:
        coef, lhs = np.array(c.coef, dtype=np.float64), float(c.lhs)
        big = float(np.max(np.abs(coef))) if coef.size else 0.0
        keep = []
        for i in np.flatnonzero(coef):
            a = float(coef[i])
            tv = model.getTransformedVar(inst.y[i])
            bound = tv.getUbGlobal() if a > 0 else tv.getLbGlobal()
            if abs(a) <= COEF_ZERO * big and abs(bound) < model.infinity():
                lhs -= a * bound                                    # a y <= a * bound: dropping the term keeps the cut valid
            else:
                keep.append((tv, a))
        if not keep:
            infeasible = infeasible or lhs > model.getParam("numerics/feastol")
            continue
        row = new_row(model, owner, f"psdcut{c.block}_{model.getNLPRows()}", lhs)
        fill_row(model, row, keep)
        infeasible = model.addCut(row, forcecut=force) or infeasible
        model.releaseRow(row)
        added += 1
    return added, infeasible
