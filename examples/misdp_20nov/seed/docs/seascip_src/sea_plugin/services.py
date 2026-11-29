"""``rt``: the services a program may call (each does nothing unless called).  Only what a program cannot do itself in a few
lines of PySCIPOpt + numpy is here.  The generic ones are below; the problem type adds its own through ``Attached.services``
(its descriptor in ``sea_plugin``); a type that supplies none has none.

When: every service here needs the SOLVING stage (a callback) and raises ``RuntimeError`` otherwise: libscip's stage checks are
compiled out, so the C call would crash the process.

  rt.T, rt.feastol                       the time limit (s), read from SCIP's ``limits/time`` when asked (the harness sets it to T before the
                                         program registers), and the plugin's tolerance ``sea_plugin.TOL``
  rt.point(model) -> ndarray             the relaxation solution when SCIP holds a valid one at this node, else the LP / pseudo
                                         solution, in instance variable order (PySCIPOpt has no relaxation-solution getter)
  rt.extern_cands(model) -> [(i, value)]              SCIP's external branching candidates (PySCIPOpt has no getter), as
                                         instance indices with the candidate value
  rt.submit(model, y, heur=None) -> bool              y (instance order) as an original-space solution; SCIP checks
                                         everything; True iff SCIP stored it

``rt.submit`` hands the point y (instance variable order) to SCIP as an ORIGINAL-space solution (``createOrigSol`` on the variables ``inst.y`` + ``trySol``):
SCIP retransforms it and checks bounds, integrality, rows and every constraint handler, those of the plugin included.  A transformed solution would raise
for a point that differs from a value presolve fixed (``setSolVal`` on a FIXED variable raises).
"""
from __future__ import annotations

from typing import Optional

import numpy as np

from sea_plugin import TOL, libscip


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
    def __init__(self, model, inst, extra: dict, T: Optional[float]):
        self._set(_model=model, _inst=inst, _T=None if T is None else float(T), feastol=TOL, **extra)

    @property
    def T(self) -> float:
        return self._T if self._T is not None else self._model.getParam("limits/time")

    def point(self, model) -> np.ndarray:
        require_solving(model, "point")
        scip = libscip.scip_ptr(model)
        if libscip._lib().SCIPisRelaxSolValid(scip):
            return np.array([libscip.relax_sol_val(scip, model.getTransformedVar(v).ptr()) for v in self._inst.y])
        return np.array([model.getSolVal(None, v) for v in self._inst.y])

    def submit(self, model, y, heur=None) -> bool:
        require_solving(model, "submit")
        y = np.asarray(y, dtype=np.float64)
        if y.shape != (self._inst.n,) or not np.all(np.isfinite(y)):
            return False
        sol = model.createOrigSol(heur)
        for v, val in zip(self._inst.y, y):
            model.setSolVal(sol, v, val)
        return model.trySol(sol, printreason=False)

    def extern_cands(self, model) -> list:
        require_solving(model, "extern_cands")
        scip = libscip.scip_ptr(model)
        index = {}
        for i, v in enumerate(self._inst.y):
            act, _, _ = libscip.probvar_sum(scip, model.getTransformedVar(v).ptr())
            index.setdefault(act, i)
        return [(index[p], val) for p, val in libscip.extern_cands(scip) if p in index]
