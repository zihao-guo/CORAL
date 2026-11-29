"""``sea_psd``: the only definition of a legal solution (the PSD blocks), owned by the runtime.

One constraint ``psd{k}`` per block.  The handler makes no algorithmic choice; it does what SCIP needs so that no illegal point is
accepted and the search cannot get stuck:

  check      every block passes ``psd.check`` (lam_min >= -feastol at the point, SCIP-SDP's float test);
  enforce    (LP, pseudo and relaxation solutions) legal -> FEASIBLE; else the unfixed variables of the violated blocks become
             SCIP's external branching candidates, all with the same score, and the result is INFEASIBLE (SCIP's own branching
             rules, or a program's, choose among them); when every such variable is fixed the node is empty for the float test
             and the result is CUTOFF (SCIP-SDP's leaf rule);
  locks      one-sided per variable, as SCIP-SDP's consLockSdp (``psd.lock_signs``).
No separation, propagation or presolving.  Priorities: SCIP-SDP's (check and enforce after integrality).
"""
from __future__ import annotations

import math

import numpy as np
from pyscipopt import SCIP_RESULT
from pyscipopt.scip import Conshdlr

from s02_solver.constraint import psd
from s02_solver.run import capi

NAME = "sea_psd"
PRIORITY = -2000000             # SCIP-SDP's enforcement and check priority (cons_sdp.c)


class SeaPsd(Conshdlr):
    def __init__(self, inst, feastol: float):
        self.inst, self.feastol = inst, float(feastol)
        self.locks = [psd.lock_signs(b) for b in inst.blocks]
        self.counts = {"enforce_feasible": 0, "enforce_branch": 0, "enforce_cutoff": 0, "check_rejected": 0}

    # ------------------------------------------------------------------ helpers
    def point(self, sol=None) -> np.ndarray:
        m = self.model
        return np.array([m.getSolVal(sol, v) for v in self.inst.y], dtype=np.float64)

    def violated(self, y) -> list:
        return [k for k, b in enumerate(self.inst.blocks) if not psd.lam_min(b, y) >= -self.feastol]

    def enforce(self, sol=None) -> dict:
        y = self.point(sol)
        bad = self.violated(y)
        if not bad:
            self.counts["enforce_feasible"] += 1
            return {"result": SCIP_RESULT.FEASIBLE}
        m = self.model
        scip = capi.scip_ptr(m)
        eps = m.getParam("numerics/epsilon")
        seen = set()
        for k in bad:
            for i in self.inst.blocks[k].support:
                act, scalar, const = capi.probvar_sum(scip, int(m.getTransformedVar(self.inst.y[int(i)]).ptr()))
                if not act or scalar == 0.0 or act in seen:
                    continue
                lo, hi = capi.var_bounds(act)
                if capi.var_is_integral(act):
                    fixed = math.ceil(lo - self.feastol) >= math.floor(hi + self.feastol)
                else:
                    fixed = not (hi - lo > eps)
                if fixed:
                    continue
                seen.add(act)
                val = (y[int(i)] - const) / scalar                 # the active variable's value at the point
                capi.add_extern_cand(scip, act, 1.0, min(max(val, lo), hi))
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
            k = int(constraint.name[3:])
            for i, sign in self.locks[k].items():
                v = self.inst.y[i] if constraint.isOriginal() else m.getTransformedVar(self.inst.y[i])
                down, up = {1: (nlocksneg, nlockspos), -1: (nlockspos, nlocksneg),
                            0: (nlockspos + nlocksneg, nlockspos + nlocksneg)}[sign]
                m.addVarLocksType(v, locktype, down, up)
        except ReferenceError:                                      # model teardown
            pass


def include(model, inst, feastol: float) -> SeaPsd:
    """Include the handler and one constraint per block (the y variables must exist)."""
    h = SeaPsd(inst, feastol)
    model.includeConshdlr(h, NAME, "PSD blocks of the MISDP (runtime-owned)", sepapriority=0, enfopriority=PRIORITY,
                          chckpriority=PRIORITY, sepafreq=-1, propfreq=-1, eagerfreq=-1, maxprerounds=0, needscons=True)
    for k in range(len(inst.blocks)):
        model.addPyCons(model.createCons(h, f"psd{k}", initial=False, separate=False, enforce=True, check=True,
                                         propagate=False, local=False, modifiable=False, dynamic=False, removable=False))
    return h
