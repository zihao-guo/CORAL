"""Types of the node-relaxation backend contract (docs/notes/wp15_contract.md section 1), shared by ``backend`` and ``lb.node``.

``NodeState`` is a plain data object (numpy arrays and tuples, no SCIP handle): everything the SDP backend reads from SCIP is in it, so the
backend is testable without SCIP.  Units: ``obj`` is SCIP's INTERNAL minimisation objective of the transformed problem (SCIPvarGetObj of
the transformed variable), bounds are SCIP's raw local / global bounds (SCIP infinity ``infinity`` = 1e20 as is), LP rows are SCIP's rows
as ``SCIPgetLPRowsData`` returns them after ``SCIPconstructLP`` + ``SCIPflushLP``.
"""
from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass
from typing import Any, Literal, Mapping, Optional

import numpy as np

# --------------------------------------------------------------------------------------------------------- contract section 1, verbatim

Status = Literal["optimal", "infeasible", "unbounded", "bound_only", "failed", "time_limit", "unavailable"]


@dataclass(frozen=True)
class BackendModel:
    payload: bytes          # immutable worker request
    digest: str             # = sha256(payload).hexdigest(), part of the stamp (C13)


@dataclass(frozen=True)
class RelaxResult:
    """Units: SCIP's INTERNAL minimisation objective of the transformed problem, WITHOUT objoffset (internal units)."""
    status: Status
    bound: Optional[float]                       # optimal: finite, == objective; bound_only: float, not NaN, < +inf (may be -inf); unbounded: -inf; others: None
    objective: Optional[float]                   # optimal: finite = the backend's objective of x_active in internal units; all others: None
    x_active: Optional[tuple]                    # optimal: len == len(node.active), finite, node.active order; all others: None
    reason: str                                  # "" for optimal/infeasible/unbounded; else a short reason string
    provenance: Mapping[str, object]             # opaque backend record (path label, raw flags, iterations); reported, never read by the core


class NodeUnsupported(Exception):
    """``assemble`` cannot build a model for this node state: the backend answers ``unavailable`` with ``reason``."""

    def __init__(self, reason: str, detail: str = ""):
        super().__init__(reason if not detail else "%s: %s" % (reason, detail))
        self.reason = reason
        self.detail = detail


# ---------------------------------------------------------------------------------------------------------------- NodeState and its tables


def _ro(a, dtype) -> np.ndarray:
    a = np.array(a, dtype=dtype)          # always a private copy
    a.setflags(write=False)
    return a


@dataclass(frozen=True)
class ColumnTable:
    """Per INSTANCE column (index j of the instance's variables, i.e. of ``H[:, j]`` of every PSD block): the state of its transformed variable at
    the moment of the snapshot."""
    status: tuple          # SCIP_VARSTATUS name per column
    probindex: np.ndarray  # int64: index into NodeState.active (= SCIPvarGetProbindex in SCIPgetVars()) for LOOSE / COLUMN columns, -1 otherwise
    glb: np.ndarray        # float64: SCIPvarGetLbGlobal of the transformed variable (SCIP infinity as is)
    gub: np.ndarray        # float64: SCIPvarGetUbGlobal

    @classmethod
    def build(cls, status, probindex, glb, gub) -> "ColumnTable":
        return cls(tuple(status), _ro(probindex, np.int64), _ro(glb, np.float64), _ro(gub, np.float64))


@dataclass(frozen=True)
class RowTable:
    """ALL current LP rows (CSR): ``lhs[i] <= sum_k val[k] * x[probindex[k]] + constant[i] <= rhs[i]`` for k in ``beg[i]:beg[i+1]``.  ``lhs`` / ``rhs``
    are SCIProwGetLhs / Rhs (infinite sides as SCIP's +-infinity), ``constant`` is SCIProwGetConstant, ``probindex`` indexes NodeState.active,
    ``is_local`` is SCIProwIsLocal (reported, not used).  Coefficients are SCIP's, zero or tiny ones included (the backend drops them)."""
    lhs: np.ndarray
    rhs: np.ndarray
    constant: np.ndarray
    beg: np.ndarray        # int64, length nrows + 1
    probindex: np.ndarray  # int64, length nnz
    val: np.ndarray        # float64, length nnz
    is_local: np.ndarray   # bool, length nrows

    @classmethod
    def build(cls, lhs, rhs, constant, beg, probindex, val, is_local=None) -> "RowTable":
        n = len(lhs)
        return cls(_ro(lhs, np.float64), _ro(rhs, np.float64), _ro(constant, np.float64), _ro(beg, np.int64), _ro(probindex, np.int64),
                   _ro(val, np.float64), _ro(np.zeros(n, dtype=bool) if is_local is None else is_local, bool))

    @classmethod
    def empty(cls) -> "RowTable":
        return cls.build([], [], [], [0], [], [])

    @property
    def nrows(self) -> int:
        return int(self.lhs.shape[0])


@dataclass(frozen=True)
class NodeState:
    """The core-built snapshot of one node (docs/notes/wp15_contract.md section 1).  Fields in the contract's order."""
    run_id: str
    invocation: int
    node: int
    depth: int
    generation: int                 # g, C13
    active: tuple                   # SCIP_VAR* addresses of SCIPgetVars(), that order; identity only
    obj: np.ndarray                 # per active var: SCIPvarGetObj (transformed, internal minimisation units)
    lb: np.ndarray                  # SCIPvarGetLbLocal
    ub: np.ndarray                  # SCIPvarGetUbLocal
    glb: np.ndarray                 # SCIPvarGetLbGlobal
    gub: np.ndarray                 # SCIPvarGetUbGlobal
    is_integral: np.ndarray         # bool, SCIPvarIsIntegral
    columns: ColumnTable
    rows: RowTable
    rows_unreadable: int            # LP rows the core could not read / map; they are NOT in ``rows``
    presolve_log: tuple             # C25 PresolveEvents (reported; this backend folds once, at the node, from ``columns``)
    epsilon: float                  # numerics/epsilon
    feastol: float                  # numerics/feastol
    infinity: float                 # SCIPinfinity
    clocktype: int                  # timing/clocktype
    node_lowerbound: float          # SCIPnodeGetLowerbound of the focus node (-infinity: none known)
    instance: Any                   # immutable instance data: ``instance.blocks`` = sequence of PSD blocks (cbf.PSDBlock: dim, A0, H)
    digest: str = ""                # sha256 of all fields but ``instance`` (see state_digest)

    @classmethod
    def build(cls, *, run_id="run", invocation=0, node=1, depth=0, generation=0, active=None, obj, lb, ub, glb=None, gub=None, is_integral=None,
              columns, rows=None, rows_unreadable=0, presolve_log=(), epsilon=1e-9, feastol, infinity=1e20, clocktype=1,
              node_lowerbound=-1e20, instance=None) -> "NodeState":
        """Freezes the arrays (private read-only copies) and computes ``digest``; ``glb`` / ``gub`` default to the local bounds."""
        n = len(obj)
        obj_, lb_, ub_ = _ro(obj, np.float64), _ro(lb, np.float64), _ro(ub, np.float64)
        st = cls(run_id=run_id, invocation=int(invocation), node=int(node), depth=int(depth), generation=int(generation),
                 active=tuple(range(n)) if active is None else tuple(active), obj=obj_, lb=lb_, ub=ub_,
                 glb=lb_ if glb is None else _ro(glb, np.float64), gub=ub_ if gub is None else _ro(gub, np.float64),
                 is_integral=_ro(np.zeros(n, dtype=bool) if is_integral is None else is_integral, bool), columns=columns,
                 rows=RowTable.empty() if rows is None else rows, rows_unreadable=int(rows_unreadable), presolve_log=tuple(presolve_log),
                 epsilon=float(epsilon), feastol=float(feastol), infinity=float(infinity), clocktype=int(clocktype),
                 node_lowerbound=float(node_lowerbound), instance=instance, digest="")
        return _replace_digest(st)


def state_digest(st: NodeState) -> str:
    """sha256 of every field but ``instance`` and ``digest`` (arrays by dtype + bytes, floats by repr)."""
    h = hashlib.sha256()

    def put(tag: str, v: Any) -> None:
        h.update(tag.encode() + b"=")
        if isinstance(v, np.ndarray):
            h.update(str(v.dtype).encode() + str(v.shape).encode() + np.ascontiguousarray(v).tobytes())
        elif isinstance(v, (tuple, list)):
            h.update(repr(tuple(v)).encode())
        else:
            h.update(repr(v).encode())
        h.update(b";")

    for name in ("run_id", "invocation", "node", "depth", "generation", "active", "obj", "lb", "ub", "glb", "gub", "is_integral",
                 "rows_unreadable", "presolve_log", "epsilon", "feastol", "infinity", "clocktype", "node_lowerbound"):
        put(name, getattr(st, name))
    put("columns.status", st.columns.status)
    for name in ("probindex", "glb", "gub"):
        put("columns." + name, getattr(st.columns, name))
    for name in ("lhs", "rhs", "constant", "beg", "probindex", "val", "is_local"):
        put("rows." + name, getattr(st.rows, name))
    return h.hexdigest()


def _replace_digest(st: NodeState) -> NodeState:
    import dataclasses
    return dataclasses.replace(st, digest=state_digest(st))


# -------------------------------------------------------------------------------------------------------- the section-1 null / finite rules

def malformed(res: RelaxResult, nactive: Optional[int] = None) -> Optional[str]:
    """None if ``res`` obeys the null / finite rules of docs/notes/wp15_contract.md section 1 (what C14 checks), else a short description."""
    def real(v):
        return isinstance(v, float) and not math.isnan(v)

    s = res.status
    if s not in ("optimal", "infeasible", "unbounded", "bound_only", "failed", "time_limit", "unavailable"):
        return "unknown status"
    if s == "optimal":
        if not (real(res.bound) and math.isfinite(res.bound) and real(res.objective) and math.isfinite(res.objective)):
            return "optimal needs finite bound and objective"
        if res.bound != res.objective:
            return "optimal bound != objective"
        if res.x_active is None or (nactive is not None and len(res.x_active) != nactive) or not all(
                isinstance(v, float) and math.isfinite(v) for v in res.x_active):
            return "optimal needs a finite x_active of length len(active)"
        return None
    if res.objective is not None or res.x_active is not None:
        return "objective / x_active must be None unless optimal"
    if s == "bound_only":
        return None if real(res.bound) and res.bound < math.inf else "bound_only needs a non-NaN bound < +inf"
    if s == "unbounded":
        return None if res.bound == -math.inf else "unbounded needs bound -inf"
    return None if res.bound is None else "bound must be None"
