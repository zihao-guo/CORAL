"""The SCIP model of an instance and its problem fingerprint.

``build_model(model, parsed)`` adds the variables ``y{i}`` (binary / integer / continuous, original bounds), the objective
``c^T y + d`` (minimise) and the linear rows ``r{j}`` (a ranged row as ``r{j}_lo`` and ``r{j}_hi``).  The PSD blocks are the
constraints ``psd{k}`` of the runtime's ``sea_psd`` handler (``constraint.handler``).

``fingerprint_of_model`` reads the original problem back from SCIP; ``fingerprint_of_instance`` computes the same digest from
the parsed CBF alone (the parent's expectation).  They agree exactly as long as nobody changed a variable's type, bounds or
objective coefficient, the objective offset or sense, or a row, and every variable a program added has objective 0;
constraints a program adds do not enter.
"""
from __future__ import annotations

import hashlib
import math

import numpy as np

VTYPES = {"B": "BINARY", "I": "INTEGER", "C": "CONTINUOUS"}


def var_types(parsed) -> list:
    out = []
    for i in range(parsed.n):
        if not parsed.is_int[i]:
            out.append("C")
        else:
            out.append("B" if (parsed.l[i] == 0.0 and parsed.u[i] == 1.0) else "I")
    return out


def row_plan(parsed) -> list:
    """[(name, lhs, rhs, idx, vals)] of the rows the model gets, coefficient zeros dropped, columns ascending."""
    B = parsed.B.tocsr()
    B.sort_indices()
    rows = []
    for j in range(B.shape[0]):
        s, e = B.indptr[j], B.indptr[j + 1]
        idx, vals = B.indices[s:e].astype(np.int64), B.data[s:e].astype(np.float64)
        keep = vals != 0.0
        idx, vals = idx[keep], vals[keep]
        lo, hi = float(parsed.b_lo[j]), float(parsed.b_hi[j])
        if math.isfinite(lo) and math.isfinite(hi) and lo != hi:
            rows.append((f"r{j}_lo", lo, math.inf, idx, vals))
            rows.append((f"r{j}_hi", -math.inf, hi, idx, vals))
        elif math.isfinite(lo) or math.isfinite(hi):
            rows.append((f"r{j}", lo, hi, idx, vals))
    return rows


def build_model(model, parsed) -> list:
    """Variables, objective and rows of ``parsed``; returns the variables y (original, index order)."""
    from pyscipopt import quicksum
    inf = model.infinity()
    ys = []
    for i, t in enumerate(var_types(parsed)):
        lo = float(parsed.l[i]) if math.isfinite(parsed.l[i]) else -inf
        hi = float(parsed.u[i]) if math.isfinite(parsed.u[i]) else inf
        ys.append(model.addVar(f"y{i}", vtype=t, lb=lo, ub=hi, obj=float(parsed.c[i])))
    model.setMinimize()
    model.addObjoffset(float(parsed.d))
    for name, lo, hi, idx, vals in row_plan(parsed):
        expr = quicksum(float(v) * ys[int(i)] for i, v in zip(idx, vals))
        if lo == hi:
            model.addCons(expr == lo, name=name)
        elif math.isfinite(lo):
            model.addCons(expr >= lo, name=name)
        else:
            model.addCons(expr <= hi, name=name)
    return ys


# ------------------------------------------------------------------------------------------------ fingerprint

def digest(sense, types, lb, ub, obj, offset, rows, n_extra_obj=0) -> str:
    """The fingerprint digest of an original problem (also used by the other problem types); ``rows`` = [(name, lo, hi, idx, vals)]."""
    h = hashlib.sha256()                                # + 0.0 maps -0.0 (a negated MAX objective) to 0.0, as SCIP stores it
    h.update((f"{sense}|{int(n_extra_obj)}|" + "|".join(types) + f"|{float(offset) + 0.0!r}").encode())
    for a in (lb, ub, obj):
        h.update((np.asarray(a, dtype=np.float64) + 0.0).tobytes())
    for name, lo, hi, idx, vals in sorted(rows, key=lambda r: r[0]):
        h.update(f"{name}|{lo + 0.0!r}|{hi + 0.0!r}".encode())
        h.update(np.asarray(idx, dtype=np.int64).tobytes())
        h.update((np.asarray(vals, dtype=np.float64) + 0.0).tobytes())
    return h.hexdigest()[:24]


def _inf(v: float, big: float = 1e20) -> float:      # big: SCIP's infinity, a guard, not an acceptance tolerance
    return math.copysign(math.inf, v) if abs(v) >= big else float(v)


def fingerprint_of_instance(parsed) -> str:
    types = [VTYPES[t] for t in var_types(parsed)]
    return digest("minimize", types, [_inf(v) for v in parsed.l], [_inf(v) for v in parsed.u], parsed.c, parsed.d,
                   [(n, _inf(lo), _inf(hi), i, v) for n, lo, hi, i, v in row_plan(parsed)])


def fingerprint_of_model(model, ys) -> str:
    """The digest of the ORIGINAL problem as SCIP holds it now (any stage)."""
    types = [v.vtype() for v in ys]
    lb = [_inf(v.getLbOriginal()) for v in ys]
    ub = [_inf(v.getUbOriginal()) for v in ys]
    obj = [v.getObj() for v in ys]                                  # an original variable keeps its original coefficient
    names = {v.name for v in ys}
    extra = sum(1 for v in model.getVars(transformed=False) if v.name not in names and v.getObj() != 0.0)
    index = {v.name: i for i, v in enumerate(ys)}
    rows = []
    for c in model.getConss(False):
        name = c.name
        if not (name.startswith("r") and name[1:].split("_")[0].isdigit()) or not c.isLinear():
            continue
        coefs = model.getValsLinear(c)
        pairs = sorted((index.get(k, -1), float(v)) for k, v in coefs.items() if v != 0.0)
        rows.append((name, _inf(model.getLhs(c)), _inf(model.getRhs(c)), [p[0] for p in pairs], [p[1] for p in pairs]))
    return digest(model.getObjectiveSense(), types, lb, ub, obj, model.getObjoffset(original=True), rows, extra)
