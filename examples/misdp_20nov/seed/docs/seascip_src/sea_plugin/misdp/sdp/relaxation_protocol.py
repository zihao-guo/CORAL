"""SDP node relaxation through SCIP-SDP 4.4.0's solver interface (sdpi, DSDP): the parent side, and the types it shares with ``sdp.node_relaxation``.

    assemble(node)  -> bytes                NodeState -> the immutable request bytes for ``sdpi.solve`` (in the worker); ``NodeUnsupported`` when there are no
                                            active variables, a column is not LOOSE / COLUMN / FIXED, the instance has no PSD blocks or a value is not finite
    interpret(raw, node) -> RelaxResult     the raw outcome -> status / bound / solution, the decision table of
                                            relax_sdp.c:4214-4370 (first match)

``NodeState`` is a plain data object (numpy arrays and tuples, no SCIP handle): everything the SDP backend reads from SCIP is in it, so the
backend is testable without SCIP.  Units: ``obj`` is SCIP's INTERNAL minimisation objective of the transformed problem (SCIPvarGetObj of
the transformed variable), bounds are SCIP's raw local / global bounds (SCIP infinity ``infinity`` = 1e20 as is), LP rows are SCIP's rows
as ``SCIPgetLPRowsData`` returns them after ``SCIPconstructLP`` + ``SCIPflushLP``.

Nothing here touches SCIP or loads the native library.  Each rule cites the SCIP-SDP source line it mirrors.
"""
from __future__ import annotations

import math
import os
from dataclasses import dataclass
from typing import Any, Literal, Optional

import numpy as np

from sea_plugin.misdp.sdp import sdpi as ws

# --------------------------------------------------------------------------------------------------------- the result of a node relaxation

@dataclass(frozen=True)
class RelaxResult:
    """Units: SCIP's INTERNAL minimisation objective of the transformed problem, WITHOUT objoffset (internal units)."""
    status: Literal["optimal", "infeasible", "unbounded", "bound_only", "failed", "time_limit", "unavailable"]
    bound: Optional[float]                       # optimal: finite, the backend's objective of x_active in internal units; bound_only: float, not NaN, < +inf (may be -inf); unbounded: -inf; others: None
    x_active: Optional[tuple]                    # optimal: len == len(node.active), finite, node.active order; all others: None
    reason: str                                  # "" for optimal/infeasible/unbounded; else a short reason string


class NodeUnsupported(Exception):
    """The exception message is the reason assemble returns an unavailable result through its caller."""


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
    are SCIProwGetLhs / Rhs (infinite sides as SCIP's +-infinity), ``constant`` is SCIProwGetConstant, ``probindex`` indexes NodeState.active.
    Coefficients are SCIP's, zero or tiny ones included (the backend drops them).  The arrays are the fresh, read-only ones of ``libscip.read_lp_rows``."""
    lhs: np.ndarray
    rhs: np.ndarray
    constant: np.ndarray
    beg: np.ndarray        # int64, length nrows + 1
    probindex: np.ndarray  # int64, length nnz
    val: np.ndarray        # float64, length nnz

    @property
    def nrows(self) -> int:
        return self.lhs.shape[0]


@dataclass(frozen=True)
class NodeState:
    """The snapshot of one node that the backend solves."""
    active: tuple                   # SCIP_VAR* addresses of SCIPgetVars(), that order; identity only
    obj: np.ndarray                 # per active var: SCIPvarGetObj (transformed, internal minimisation units)
    lb: np.ndarray                  # SCIPvarGetLbLocal
    ub: np.ndarray                  # SCIPvarGetUbLocal
    is_integral: np.ndarray         # bool, SCIPvarIsIntegral
    columns: ColumnTable
    rows: RowTable
    rows_unreadable: bool           # some LP row could not be read / mapped by the core; it is NOT in ``rows``
    epsilon: float                  # numerics/epsilon
    feastol: float                  # numerics/feastol
    infinity: float                 # SCIPinfinity
    clocktype: int                  # timing/clocktype
    node_lowerbound: float          # SCIPnodeGetLowerbound of the focus node (-infinity: none known)
    instance: Any                   # immutable instance data: ``instance.blocks`` = sequence of PSD blocks (cbf.PSDBlock: dim, A0, H)

    @classmethod
    def build(cls, *, active, obj, lb, ub, is_integral, columns, rows, rows_unreadable, epsilon, feastol, infinity, clocktype, node_lowerbound,
              instance) -> "NodeState":
        """Freezes the arrays (private read-only copies)."""
        return cls(active=tuple(active), obj=_ro(obj, np.float64), lb=_ro(lb, np.float64), ub=_ro(ub, np.float64), is_integral=_ro(is_integral, bool),
                   columns=columns, rows=rows, rows_unreadable=bool(rows_unreadable), epsilon=float(epsilon), feastol=float(feastol),
                   infinity=float(infinity), clocktype=int(clocktype), node_lowerbound=float(node_lowerbound), instance=instance)


SOLVER_FILE = os.path.abspath(ws.__file__)      # loaded by file path in the worker
SUPPORTED_STATUS = ("LOOSE", "COLUMN", "FIXED")


# ------------------------------------------------------------------------------------------------------------------------------ helpers

def _blocks(node: NodeState):
    blocks = getattr(node.instance, "blocks", None)
    if blocks is None:
        raise NodeUnsupported("malformed_node_state")
    return blocks


def _column_gate(node: NodeState, blocks) -> None:
    """Any column whose transformed variable is not LOOSE / COLUMN / FIXED => unsupported_column_status."""
    cols = node.columns
    for st in cols.status:
        if st not in SUPPORTED_STATUS:
            raise NodeUnsupported("unsupported_column_status")
    for blk in blocks:
        if blk.H.shape[1] != len(cols.status):
            raise NodeUnsupported("malformed_node_state")


# ------------------------------------------------------------------------------------------------------------------------------ blocks

_BLOCK_CACHE: dict = {}


def _block_columns(blk):
    """Per block: ({column: (row, col, val) arrays}, A_0 entries (row, col, val)) in SCIP-SDP's convention  sum_j A_j y_j - A_0 >= 0 with the lower
    triangle only (row >= col), A_0 = -D, entries ordered by (row, col).  Derived from the immutable PSDBlock once per block object."""
    hit = _BLOCK_CACHE.get(id(blk))
    if hit is not None:                           # the record holds ``blk``: its id cannot belong to another object while the record exists
        return hit[1]
    n = int(blk.dim)
    H = blk.H
    cols = {}
    for j in np.flatnonzero(np.diff(H.indptr)):
        idx = H.indices[H.indptr[j]:H.indptr[j + 1]].astype(np.int64)
        val = H.data[H.indptr[j]:H.indptr[j + 1]]
        r, c = idx // n, idx % n
        keep = r >= c
        r, c, val = r[keep], c[keep], val[keep]
        order = np.lexsort((c, r))
        cols[int(j)] = (r[order].astype(np.int32), c[order].astype(np.int32), val[order])
    D = blk.A0
    rr, cc = np.nonzero(np.tril(D) != 0.0)                       # row-major order
    const = (rr.astype(np.int32), cc.astype(np.int32), -D[rr, cc])
    if len(_BLOCK_CACHE) >= 16:
        _BLOCK_CACHE.pop(next(iter(_BLOCK_CACHE)))
    _BLOCK_CACHE[id(blk)] = (blk, (cols, const))
    return cols, const


def fold_block(node: NodeState, cols):
    """Fixed-column folding, mirroring ``fixAndAggrVars``'s fixed branch (cons_sdp.c:4538-4605) for one block (``cols``: its columns, ``_block_columns``).

    A block column j is folded iff its variable's status is FIXED or SCIPisEQ(glb, gub) (|glb - gub| <= epsilon; cons_sdp.c:4538).  The value
    substituted is the GLOBAL lower bound glb.  If SCIPisEQ(glb, 0) (|glb| <= epsilon; 4561) the contribution vanishes, otherwise the entries
    val * glb are saved (4568-4577).  The column leaves the block by swap-with-last (4590-4600) and the position is examined again.  Returns
    (kept columns in the resulting block order, saved (row, col, val) lists in save order)."""
    eps = node.epsilon
    kept = list(cols)                                              # consdata->vars order: columns with nonzeros, ascending
    srow, scol, sval = [], [], []
    v = 0
    while v < len(kept):
        j = kept[v]
        glb, gub = float(node.columns.glb[j]), float(node.columns.gub[j])
        if node.columns.status[j] == "FIXED" or abs(glb - gub) <= eps:
            if not abs(glb) <= eps:                                # ! SCIPisEQ(scip, glb, 0.0)
                r, c, val = cols[j]
                srow.append(r)
                scol.append(c)
                sval.append(val * glb)                             # savedval = consdata->val * SCIPvarGetLbGlobal(var)
            kept[v] = kept[-1]                                     # the last variable moves into the empty spot, v is examined again
            kept.pop()
        else:
            v += 1
    e32, f64 = np.zeros(0, dtype=np.int32), np.zeros(0, dtype=np.float64)
    return ((kept, np.concatenate(srow), np.concatenate(scol), np.concatenate(sval)) if srow else (kept, e32, e32, f64))


def _marshal_blocks(node: NodeState, blocks):
    out = []
    probindex = node.columns.probindex
    e32, f64 = np.zeros(0, dtype=np.int32), np.zeros(0, dtype=np.float64)
    for blk in blocks:
        cols, (crow, ccol, cval) = _block_columns(blk)
        kept, frow, fcol, fval = fold_block(node, cols)
        var = np.array([probindex[j] for j in kept], dtype=np.int32)
        nnz = np.array([cols[j][0].size for j in kept], dtype=np.int32)
        row = np.concatenate([cols[j][0] for j in kept]) if kept else e32
        col = np.concatenate([cols[j][1] for j in kept]) if kept else e32
        val = np.concatenate([cols[j][2] for j in kept]) if kept else f64
        out.append(ws.Block(blk.dim, var, nnz, row, col, val, crow, ccol, cval, frow, fcol, fval))
    return out


# ------------------------------------------------------------------------------------------------------------------------------ LP rows

def lp_rows(node: NodeState):
    """putLpDataInInterface (relax_sdp.c:769-958): one sdpi row per SCIP row with both sides; an infinite side stays SCIP's +-infinity
    (838-844: ``! SCIPisInfinity(scip, -rowlhs)`` => rowlhs -= constant, likewise rhs), coefficients with SCIPisZero (|v| <= epsilon) dropped
    (851), the column index is the sdpi index (= probindex)."""
    R = node.rows
    m = R.nrows
    inf, eps = node.infinity, node.epsilon
    lhs = np.where(-R.lhs >= inf, R.lhs, R.lhs - R.constant)
    rhs = np.where(R.rhs >= inf, R.rhs, R.rhs - R.constant)
    keep = ~(np.abs(R.val) <= eps)
    rowid = np.repeat(np.arange(m), np.diff(R.beg))
    kept_per_row = np.bincount(rowid[keep], minlength=m)
    beg = np.cumsum(np.concatenate([[0], kept_per_row]))[:-1]
    return dict(lhs=lhs, rhs=rhs, beg=beg, ind=R.probindex[keep], val=R.val[keep])


# ------------------------------------------------------------------------------------------------------------------------------ assemble

def assemble(node: NodeState) -> bytes:
    """The immutable worker request for this node: the PSD blocks (fixed columns folded), the LP rows and the parameters.  Pure function of ``node`` (the instance is immutable).  Raises NodeUnsupported."""
    if not node.active:
        raise NodeUnsupported("no_active_variables")
    blocks = _blocks(node)
    _column_gate(node, blocks)
    if not (np.all(np.isfinite(node.obj)) and not np.any(np.isnan(node.lb)) and not np.any(np.isnan(node.ub)) and math.isfinite(node.epsilon)
            and math.isfinite(node.feastol) and math.isfinite(node.infinity)):
        raise NodeUnsupported("malformed_node_state")
    if np.any(np.isnan(node.columns.glb)) or np.any(np.isnan(node.columns.gub)):
        raise NodeUnsupported("malformed_node_state")
    inf = node.infinity
    lb = np.where(node.lb <= -inf, -inf, node.lb)                  # values beyond SCIP's infinity are SCIP's infinity
    ub = np.where(node.ub >= inf, inf, node.ub)
    sdp_blocks = _marshal_blocks(node, blocks)
    lp = lp_rows(node)
    enforceslater = -node.node_lowerbound >= inf             # relax_sdp.c:4153: SCIPisInfinity(scip, -SCIPnodeGetLowerbound(node))
    return ws.encode_request(
        obj=node.obj, lb=lb, ub=ub, isint=node.is_integral, blocks=sdp_blocks, lp=lp, enforceslater=enforceslater,
        clocktype=node.clocktype, epsilon=node.epsilon, feastol=node.feastol,
        maxcoef=np.max(np.abs(node.obj)))                    # relax_sdp.c:4735-4745: max_j |SCIPvarGetObj| over SCIPgetVars


# ------------------------------------------------------------------------------------------------------------------------------ interpret

def _res(status, bound=None, x=None, reason=""):
    return RelaxResult(status=status, bound=bound, x_active=x, reason=reason)


def interpret(raw: bytes, node: NodeState) -> RelaxResult:
    """The decision table of relax_sdp.c:4214-4370, first match, on the RAW outcome ``raw`` (bytes of ``sdpi.solve``).  Pure."""
    try:
        r, y = ws.decode_response(raw)
    except Exception:                                               # undecodable reply: nothing about the node is known
        return _res("failed", reason="malformed_raw")
    if r.get("error"):                                              # any sdpi retcode != OKAY is SCIP_CALL abort => SCIP error
        return _res("failed", reason="solver_error")
    f = r.get("flags") or {}
    inf = node.infinity
    incomplete = node.rows_unreadable                               # rows missing from the model => at most bound_only

    def kept_node_bound():
        # an admissible bound that is not the solver's: the node's own, if it is finite; otherwise nothing
        nlb = node.node_lowerbound
        if -inf < nlb < inf:
            return _res("bound_only", bound=nlb, reason="lp_row_unmapped")
        return _res("failed", reason="lp_row_unmapped")

    if r.get("acceptable"):
        if f.get("IsDualInfeasible"):                               # 4268-4279
            return kept_node_bound() if incomplete else _res("infeasible")
        if f.get("IsDualUnbounded"):                                # 4288-4296
            return _res("unbounded", bound=-math.inf)
        if f.get("IsPrimalFeasible") and f.get("IsDualFeasible"):   # 4297-4337
            obj = r.get("objforscip")
            if obj is None or y is None or y.shape != (len(node.active),):
                return _res("failed", reason="malformed_raw")
            if not (isinstance(obj, float) and math.isfinite(obj)) or not np.all(np.isfinite(y)):
                return _res("failed", reason="non_finite_result")
            if incomplete:
                return _res("bound_only", bound=obj, reason="lp_row_unmapped")
            return _res("optimal", bound=obj, x=tuple(float(v) for v in y))
        return _res("failed", reason="acceptable_unclassified")     # calcRelax falls through here: DIDNOTRUN
    if f.get("IsTimelimExc"):                                       # 4343-4347
        return _res("time_limit", reason="time_limit")
    objlb = r.get("objlb")
    if objlb is None:                                               # GetLowerObjbound was not called (cannot happen on this branch)
        return _res("failed", reason="malformed_raw")
    if isinstance(objlb, float) and math.isnan(objlb):
        return _res("failed", reason="non_finite_result")
    if not objlb >= inf:                                            # 4351-4357 (!SCIPisInfinity(objlb)), -inf included
        bound = -math.inf if objlb <= -inf else float(objlb)
        return _res("bound_only", bound=bound, reason="not_acceptable_bound")
    nlb = node.node_lowerbound                                      # objlb is SCIP infinity: use the node's own bound if there is one
    if not (-nlb >= inf) and nlb < inf:                             # 4358-4362 (NaN and +infinity are no bound)
        return _res("bound_only", bound=nlb, reason="kept_node_bound")
    return _res("failed", reason="no_bound_available")             # 4363-4368, SCIP_ERROR
