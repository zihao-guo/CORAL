"""Point submission (a service: nothing happens unless a program calls it).

``submit(model, inst, y, heur=None)`` hands the point y (instance variable order) to SCIP as an ORIGINAL-space solution
(``createOrigSol`` on the variables ``inst.y`` + ``trySol``): SCIP retransforms it and checks bounds, integrality, rows and every
constraint handler, those of the runtime included.  Returns True iff SCIP stored it.  A transformed solution would raise for a point that
differs from a value presolve fixed (``setSolVal`` on a FIXED variable, docs/notes/open_interface_toy_tests.md).
"""
from __future__ import annotations

import numpy as np


def submit(model, inst, y, heur=None) -> bool:
    y = np.asarray(y, dtype=np.float64)
    if y.shape != (inst.n,) or not np.all(np.isfinite(y)):
        return False
    sol = model.createOrigSol(heur)
    for v, val in zip(inst.y, y):
        model.setSolVal(sol, v, float(val))
    return bool(model.trySol(sol, printreason=False, completely=False, checkbounds=True, checkintegrality=True,
                             checklprows=True, free=True))
