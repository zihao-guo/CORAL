"""Native: any instance file SCIP reads itself (LP, MPS, CIP, ...), solved as it is.  The second problem type: it needs no handler and
no service, SCIP's own constraints define the legal solutions.  The original problem is its variables (type, bounds, objective), its
sense and offset, and its constraints: name, handler and sides of every one, the coefficients of the linear ones."""
from __future__ import annotations

from typing import NamedTuple

import numpy as np

from sea_plugin.problem_types import Attached, digest, linear_terms, original_variables

NAME = "native"
SETTINGS = {}


class Data(NamedTuple):
    path: str
    sense: str                  # "MIN" | "MAX"


class Inst(NamedTuple):
    sense: str
    n: int
    y: tuple                    # the original variables
    cons: tuple                 # the names of the original constraints


def _model(path: str, feastol: float = None):
    from pyscipopt import Model
    model = Model()
    model.hideOutput()
    if feastol is not None:
        model.setParam("numerics/feastol", feastol)
    model.readProblem(path)
    return model


def _sense(model) -> str:
    return "MAX" if model.getObjectiveSense() == "maximize" else "MIN"


def _inst(model) -> Inst:
    y = tuple(model.getVars())
    return Inst(_sense(model), len(y), y, tuple(c.name for c in model.getConss(False)))


def read(path: str) -> Data:
    return Data(path, _sense(_model(path)))


def build(model, data) -> Inst:
    model.readProblem(data.path)
    return _inst(model)


def attach(model, inst, spawn, legality: bool = True) -> Attached:
    return Attached((), {}, lambda: None, dict)


def _sides(model, c):
    try:
        return model.getLhs(c), model.getRhs(c)
    except Warning:                         # a handler PySCIPOpt has no side getters for (SOS1, indicator, ...): name and handler only
        return 0.0, 0.0


def fingerprint_model(model, inst, att=None) -> str:
    types, obj, index, extra = original_variables(model, inst.y)
    cons, rows = set(inst.cons), []
    for c in model.getConss(False):
        if c.name not in cons:
            continue
        lhs, rhs = _sides(model, c)
        idx, vals = linear_terms(model, c, index) if c.isLinear() else ([], [])
        rows.append((f"{c.name}|{c.getConshdlrName()}", lhs, rhs, idx, vals))
    return digest(model.getObjectiveSense(), types, [v.getLbOriginal() for v in inst.y], [v.getUbOriginal() for v in inst.y], obj, model.getObjoffset(), rows, extra)


def fingerprint(data) -> str:
    model = _model(data.path)
    return fingerprint_model(model, _inst(model))


def feasible(data, y, tol: float) -> bool:
    model = _model(data.path, tol)
    y = np.asarray(y, dtype=np.float64)
    variables = model.getVars()
    if y.shape != (len(variables),) or not np.all(np.isfinite(y)):
        return False
    sol = model.createOrigSol()
    for v, value in zip(variables, y):
        model.setSolVal(sol, v, value)
    return model.checkSol(sol, printreason=False, completely=True, original=True)


def objective(data, y) -> float:
    model = _model(data.path)
    c = [v.getObj() for v in model.getVars()]
    value = float(np.dot(c, np.asarray(y, dtype=np.float64))) + model.getObjoffset()
    return -value if data.sense == "MAX" else value
