"""``rt``: the services a program may call (each does nothing unless called).  Only what a program cannot do itself in a few
lines of PySCIPOpt + numpy is here.  The generic ones are below; the problem type adds its own through ``Attached.services``
(``instance/<type>.py``); a type that supplies none has none.

When: every service here needs the SOLVING stage (a callback) and raises ``RuntimeError`` otherwise: libscip's stage checks are
compiled out, so the C call would crash the process.

  rt.T, rt.feastol                       the protocol's time limit (s) and SCIP's feasibility tolerance
  rt.point(model) -> ndarray             the relaxation solution when SCIP holds a valid one at this node, else the LP / pseudo
                                         solution, in instance variable order (PySCIPOpt has no relaxation-solution getter)
  rt.extern_cands(model) -> [(i, value)]              SCIP's external branching candidates (PySCIPOpt has no getter), as
                                         instance indices with the candidate value
  rt.submit(model, y, heur=None) -> bool              y (instance order) as an original-space solution; SCIP checks
                                         everything; True iff SCIP stored it (``ub.submit``)
"""
from __future__ import annotations

import numpy as np

from s02_solver.run import capi
from s02_solver.ub import submit as ub_submit


def require_solving(model, service: str) -> None:
    from pyscipopt import SCIP_STAGE
    if model.getStage() != SCIP_STAGE.SOLVING:
        raise RuntimeError(f"rt.{service} may only be called during the solve (SCIP stage SOLVING, i.e. inside a callback)")


class Frozen:
    def __setattr__(self, name, value):
        raise AttributeError("rt is read-only")

    def _set(self, **kw):
        for k, v in kw.items():
            object.__setattr__(self, k, v)


class Services(Frozen):
    def __init__(self, inst, T: float, feastol: float, extra: dict):
        self._set(_inst=inst, T=float(T), feastol=float(feastol), **extra)

    def point(self, model) -> np.ndarray:
        require_solving(model, "point")
        scip = capi.scip_ptr(model)
        if capi._lib().SCIPisRelaxSolValid(scip):
            return np.array([capi.relax_sol_val(scip, int(model.getTransformedVar(v).ptr())) for v in self._inst.y])
        return np.array([model.getSolVal(None, v) for v in self._inst.y])

    def submit(self, model, y, heur=None) -> bool:
        require_solving(model, "submit")
        return ub_submit.submit(model, self._inst, y, heur)

    def extern_cands(self, model) -> list:
        require_solving(model, "extern_cands")
        scip = capi.scip_ptr(model)
        index = {}
        for i, v in enumerate(self._inst.y):
            act, _, _ = capi.probvar_sum(scip, int(model.getTransformedVar(v).ptr()))
            index.setdefault(act, i)
        return [(index[p], val) for p, val, _ in capi.extern_cands(scip) if p in index]
