"""The read-only instance a program receives (``register(model, inst, rt)``), the SCIP model of an instance and its problem fingerprint.

Minimisation space: ``c`` and ``d`` are negated for a MAX instance (``sense`` keeps the original sense), so the objective
SCIP minimises is ``c^T y + d``.  Block ``k`` is ``S_k(y) = A0 + sum_i y_i A_i >= 0``.  Every array is a read-only copy;
``y`` holds the original SCIP variables (index i is column i of every matrix).

``build_model(model, parsed)`` adds the variables ``y{i}`` (binary / integer / continuous, original bounds), the objective
``c^T y + d`` (minimise) and the linear rows ``r{j}`` (a ranged row as ``r{j}_lo`` and ``r{j}_hi``).  The PSD blocks are the
constraints ``psd{k}`` of the plugin's ``sea_psd`` handler (``misdp/psd_handler.py``).

``fingerprint_of_model`` reads the original problem back from SCIP; ``fingerprint_of_instance`` computes the same digest from
the parsed CBF alone (the parent's expectation).  They agree exactly as long as nobody changed a variable's type, bounds or
objective coefficient, the objective offset or sense, or a row, and every variable a program added has objective 0;
constraints a program adds do not enter.

The PSD blocks enter too: the fingerprint holds the constraints of the handler (``psd0`` ... in index order, handler ``sea_psd``) and the digest
of the block data the HANDLER holds (its own private copy of the instance: the program cannot reach it through ``inst``).  Not covered: constraints,
cuts and variables a program ADDS (a wrong one can cut off the optimum; only the incumbent's exact check and the reference bounds catch the
consequences), SCIP parameters that are not pinned, and the code of the plugin's own handlers (identity: ``plugin_tree``).
"""
from __future__ import annotations

import hashlib
import math

import numpy as np
import scipy.sparse as sp

from sea_plugin.misdp import psd_checks
from sea_plugin.misdp.cbf import assemble_block
from sea_plugin.problem_types import digest, linear_terms, original_variables


def _ro(a) -> np.ndarray:
    a = np.array(a)
    a.flags.writeable = False
    return a


def _ro_sparse(m):
    """A copy of a sparse matrix whose arrays cannot be written (the one private copy: the callers do not copy before)."""
    m = m.copy()
    for arr in (m.data, m.indices, m.indptr):
        arr.flags.writeable = False
    return m


class _Frozen:
    """No attribute can be assigned once ``__init__`` is done (``_frozen``): the program holds these objects, the plugin's own copies are separate."""

    def __setattr__(self, name, value):
        if self.__dict__.get("_frozen"):
            raise AttributeError(f"{type(self).__name__} is read-only: {name!r} cannot be assigned")
        object.__setattr__(self, name, value)


class _Coefficients:
    """``block.A[i]`` = A_i as a sparse ``dim x dim`` matrix, built on first use."""

    def __init__(self, H: sp.csc_matrix, dim: int):
        self._H, self._dim, self._cache = H, dim, {}

    def __len__(self) -> int:
        return self._H.shape[1]

    def __getitem__(self, i) -> sp.csr_matrix:
        i = int(i)
        if i not in self._cache:
            self._cache[i] = sp.csr_matrix(self._H[:, i].toarray().reshape(self._dim, self._dim))
        return self._cache[i]


class Block(_Frozen):
    """One PSD block: ``dim``, ``A0`` (dense), ``H`` (CSC, column i = vec(A_i) row-major), ``A[i]``, ``support`` (the columns
    with a nonzero A_i) and ``assemble(y)``."""

    def __init__(self, blk):
        self.dim = blk.dim
        self.A0 = _ro(blk.A0)
        self.H = _ro_sparse(blk.H)
        self.A = _Coefficients(self.H, self.dim)
        self.support = _ro(np.flatnonzero(np.diff(self.H.indptr)))
        self._frozen = True

    def assemble(self, y) -> np.ndarray:
        return assemble_block(self.A0, self.H, self.dim, y)


class Instance(_Frozen):
    """sense, n, c, d, l, u, int_idx, is_int, B, b_lo, b_hi (rows b_lo <= B y <= b_hi), blocks and y (the original
    SCIP variables).  The problem data only: nothing derived."""

    def __init__(self, parsed, y):
        self.sense = parsed.sense
        self.n = parsed.n
        self.c, self.d = _ro(parsed.c), parsed.d
        self.l, self.u = _ro(parsed.l), _ro(parsed.u)
        self.int_idx, self.is_int = _ro(parsed.int_idx), _ro(parsed.is_int)
        self.B, self.b_lo, self.b_hi = _ro_sparse(parsed.B), _ro(parsed.b_lo), _ro(parsed.b_hi)
        self.blocks = tuple(Block(b) for b in parsed.blocks)
        self.y = tuple(y)
        self._frozen = True

    def private(self) -> "Instance":
        """A copy that shares no array with this one: what the plugin keeps for itself (the handler, the node SDP) while the program holds ``self``."""
        return Instance(self, self.y)


VTYPES = {"B": "BINARY", "I": "INTEGER", "C": "CONTINUOUS"}


def var_types(parsed) -> list:
    out = []
    for i, is_integer in enumerate(parsed.is_int):                  # ``MISDPInstance.is_int`` builds the mask at every access: once
        out.append("C" if not is_integer else ("B" if parsed.l[i] == 0.0 and parsed.u[i] == 1.0 else "I"))
    return out


def row_plan(parsed) -> list:
    """[(name, lhs, rhs, idx, vals)] of the rows the model gets, coefficient zeros dropped, columns ascending."""
    B = parsed.B
    B.sort_indices()
    rows = []
    for j in range(B.shape[0]):
        s, e = B.indptr[j], B.indptr[j + 1]
        idx, vals = B.indices[s:e], B.data[s:e]
        keep = vals != 0.0
        idx, vals = idx[keep], vals[keep]
        lo, hi = float(parsed.b_lo[j]), float(parsed.b_hi[j])
        if math.isfinite(lo) and math.isfinite(hi) and lo != hi:
            rows.append((f"r{j}_lo", lo, math.inf, idx, vals))
            rows.append((f"r{j}_hi", -math.inf, hi, idx, vals))
        elif math.isfinite(lo) or math.isfinite(hi):
            rows.append((f"r{j}", lo, hi, idx, vals))
    return rows


def unrepresentable(parsed, big: float) -> list:
    """What SCIP cannot hold of ``parsed``: every FINITE number (bound, side, row or objective coefficient, objective constant) whose magnitude is at or beyond SCIP's infinity
    ``big`` (1e20 by default).  SCIP reads such a number as infinite, while the Lean text and the certificate read it as the finite number it is: the model would be another problem.
    -> [(what, where, value)], at most 3 of each kind.  An ABSENT bound or side is a signed infinity in ``parsed`` and is not listed."""
    out = []
    for what, arr in (("lower bound of variable", parsed.l), ("upper bound of variable", parsed.u), ("objective coefficient of variable", parsed.c),
                      ("lower side of row", parsed.b_lo), ("upper side of row", parsed.b_hi), ("row coefficient", parsed.B.data)):
        a = np.asarray(arr, dtype=np.float64)
        for i in np.flatnonzero(np.isfinite(a) & (np.abs(a) >= big))[:3].tolist():
            out.append((what, i, float(a[i])))
    if math.isfinite(parsed.d) and abs(parsed.d) >= big:
        out.append(("objective constant", 0, parsed.d))
    return out


def build_model(model, parsed) -> list:
    """Variables, objective and rows of ``parsed``; returns the variables y (original, index order).  A finite number at or beyond SCIP's infinity is refused (``ValueError``)."""
    from pyscipopt import quicksum
    inf = model.infinity()
    bad = unrepresentable(parsed, inf)
    if bad:
        raise ValueError("the instance has finite numbers that SCIP cannot represent (its infinity is %g: it reads them as infinite, the certificate and the Lean text as finite): %s"
                         % (inf, "; ".join(f"{w} {i} = {v:g}" for w, i, v in bad[:6])))
    ys = []
    for i, t in enumerate(var_types(parsed)):
        lo = float(parsed.l[i]) if math.isfinite(parsed.l[i]) else -inf
        hi = float(parsed.u[i]) if math.isfinite(parsed.u[i]) else inf
        ys.append(model.addVar(f"y{i}", vtype=t, lb=lo, ub=hi, obj=float(parsed.c[i])))
    model.setMinimize()
    model.addObjoffset(parsed.d)
    for name, lo, hi, idx, vals in row_plan(parsed):
        expr = quicksum(float(v) * ys[i] for i, v in zip(idx, vals))
        if lo == hi:
            model.addCons(expr == lo, name=name)
        elif math.isfinite(lo):
            model.addCons(expr >= lo, name=name)
        else:
            model.addCons(expr <= hi, name=name)
    return ys


# ------------------------------------------------------------------------------------------------ fingerprint

def psd_digest(blocks) -> str:
    """The digest of the PSD blocks' data (dimension, constant, stacked coefficients, bytes as stored): what the handler holds of the problem."""
    h = hashlib.sha256()
    for blk in blocks:
        H = blk.H
        h.update(f"{blk.dim}|".encode())
        for arr, dt in ((blk.A0 + 0.0, np.float64), (H.indptr, np.int64), (H.indices, np.int64), (H.data, np.float64)):
            h.update(np.ascontiguousarray(arr, dtype=dt).tobytes() + b"|")
    return h.hexdigest()[:24]


def psd_part(names, held: str) -> str:
    """The PSD part of a fingerprint: the constraints (handler and names in index order) and the digest of the data the handler holds."""
    return f"{psd_checks.HANDLER}:" + ",".join(names) + ":" + held


def _inf(v: float) -> float:
    return math.copysign(math.inf, v) if abs(v) >= 1e20 else v      # 1e20: SCIP's infinity, a guard, not an acceptance tolerance


def fingerprint_of_instance(parsed) -> str:
    types = [VTYPES[t] for t in var_types(parsed)]
    return digest("minimize", types, [_inf(v) for v in parsed.l], [_inf(v) for v in parsed.u], parsed.c, parsed.d,
                   [(n, _inf(lo), _inf(hi), i, v) for n, lo, hi, i, v in row_plan(parsed)],
                   psd=psd_part([psd_checks.cons_name(k) for k in range(len(parsed.blocks))], psd_digest(parsed.blocks)))


def fingerprint_of_model(model, ys, held: str) -> str:
    """The digest of the ORIGINAL problem as SCIP holds it now (any stage); ``held``: ``psd_digest`` of the blocks the PSD handler holds."""
    types, obj, index, extra = original_variables(model, ys)         # an original variable keeps its original coefficient
    lb, ub = [_inf(v.getLbOriginal()) for v in ys], [_inf(v.getUbOriginal()) for v in ys]
    rows, psd_names = [], []
    for c in model.getConss(False):
        name = c.name
        if c.getConshdlrName() == psd_checks.HANDLER:
            psd_names.append(name)
        if not (name.startswith("r") and name[1:].split("_")[0].isdigit()) or not c.isLinear():
            continue
        idx, vals = linear_terms(model, c, index)
        rows.append((name, _inf(model.getLhs(c)), _inf(model.getRhs(c)), idx, vals))
    psd_names.sort(key=lambda s: (len(s), s))
    return digest(model.getObjectiveSense(), types, lb, ub, obj, model.getObjoffset(), rows, extra, psd=psd_part(psd_names, held))
