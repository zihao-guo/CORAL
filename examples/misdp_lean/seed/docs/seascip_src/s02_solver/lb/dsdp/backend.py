"""SDP node relaxation through SCIP-SDP 4.4.0's solver interface (sdpi, DSDP): the parent side.

    available(node) -> None | reason        the column gate (every instance column LOOSE / COLUMN / FIXED)
    assemble(node)  -> BackendModel         NodeState -> the immutable request bytes for ``solve.solve`` (in the worker)
    interpret(raw, model, node) -> RelaxResult   the raw outcome -> status / bound / solution, the decision table of
                                            relax_sdp.c:4214-4370 (first match)

Nothing here touches SCIP or loads the native library.  Each rule cites the SCIP-SDP source line it mirrors.
"""
from __future__ import annotations

import hashlib
import math
import os
from typing import Optional

import numpy as np

from s02_solver.lb.dsdp import solve as ws
from s02_solver.lb.dsdp.types import BackendModel, NodeState, NodeUnsupported, RelaxResult

SOLVER_FILE = os.path.abspath(ws.__file__)      # loaded by file path in the worker
SUPPORTED_STATUS = ("LOOSE", "COLUMN", "FIXED")


# ------------------------------------------------------------------------------------------------------------------------------ helpers

def _finite(a: np.ndarray) -> bool:
    return bool(np.all(np.isfinite(a)))


def _blocks(node: NodeState):
    inst = node.instance
    blocks = getattr(inst, "blocks", None)
    if blocks is None:
        raise NodeUnsupported("malformed_node_state", "instance has no PSD blocks")
    return list(blocks)


def _check_shapes(node: NodeState) -> int:
    n = len(node.active)
    if n == 0:
        raise NodeUnsupported("no_active_variables")
    for f in ("obj", "lb", "ub", "glb", "gub", "is_integral"):
        if getattr(node, f).shape != (n,):
            raise NodeUnsupported("malformed_node_state", "%s has shape %s, expected (%d,)" % (f, getattr(node, f).shape, n))
    cols = node.columns
    m = len(cols.status)
    if not (cols.probindex.shape == cols.glb.shape == cols.gub.shape == (m,)):
        raise NodeUnsupported("malformed_node_state", "column table arrays disagree")
    return n


def _column_gate(node: NodeState, n: int, blocks) -> None:
    """B1: any column whose transformed variable is not LOOSE / COLUMN / FIXED => unsupported_column_status.  Consistency of probindex with the
    status (LOOSE / COLUMN <=> active) is checked too."""
    cols = node.columns
    for j, st in enumerate(cols.status):
        if st not in SUPPORTED_STATUS:
            raise NodeUnsupported("unsupported_column_status", "column %d is %s" % (j, st))
        p = int(cols.probindex[j])
        if st == "FIXED":
            if p != -1:
                raise NodeUnsupported("malformed_node_state", "FIXED column %d has probindex %d" % (j, p))
        elif not (0 <= p < n):
            raise NodeUnsupported("malformed_node_state", "%s column %d has probindex %d" % (st, j, p))
    for blk in blocks:
        if blk.H.shape[1] != len(cols.status):
            raise NodeUnsupported("malformed_node_state", "PSD block has %d columns, column table %d" % (blk.H.shape[1], len(cols.status)))


def available(node: NodeState) -> Optional[str]:
    """None = usable, else a short reason string (pure, no marshalling)."""
    if not os.path.isfile(ws.LIB_PATH):
        return "backend_unavailable"
    try:
        n = _check_shapes(node)
        _column_gate(node, n, _blocks(node))
    except NodeUnsupported as e:
        return e.reason
    return None


# ------------------------------------------------------------------------------------------------------------------------------ B3 blocks

_BLOCK_CACHE: dict = {}


def _block_columns(blk):
    """Per block: ({column: (row, col, val) arrays}, A_0 entries (row, col, val)) in SCIP-SDP's convention  sum_j A_j y_j - A_0 >= 0 with the lower
    triangle only (row >= col), A_0 = -D, entries ordered by (row, col).  Derived from the immutable PSDBlock once per block object."""
    hit = _BLOCK_CACHE.get(id(blk))
    if hit is not None and hit[0] is blk:
        return hit[1]
    n = int(blk.dim)
    H = blk.H.tocsc()
    cols = {}
    for j in np.flatnonzero(np.diff(H.indptr)):
        idx = H.indices[H.indptr[j]:H.indptr[j + 1]].astype(np.int64)
        val = H.data[H.indptr[j]:H.indptr[j + 1]]
        r, c = idx // n, idx % n
        keep = r >= c
        r, c, val = r[keep], c[keep], val[keep]
        order = np.lexsort((c, r))
        cols[int(j)] = (r[order].astype(np.int32), c[order].astype(np.int32), val[order].astype(np.float64))
    D = np.asarray(blk.A0, dtype=np.float64)
    rr, cc = np.nonzero(np.tril(D) != 0.0)                       # row-major order
    const = (rr.astype(np.int32), cc.astype(np.int32), -D[rr, cc])
    if len(_BLOCK_CACHE) >= 16:
        _BLOCK_CACHE.pop(next(iter(_BLOCK_CACHE)))
    _BLOCK_CACHE[id(blk)] = (blk, (cols, const))
    return cols, const


def fold_block(node: NodeState, blk):
    """Fixed-column folding, mirroring ``fixAndAggrVars``'s fixed branch (cons_sdp.c:4538-4605) for one block.

    A block column j is folded iff its variable's status is FIXED or SCIPisEQ(glb, gub) (|glb - gub| <= epsilon; cons_sdp.c:4538).  The value
    substituted is the GLOBAL lower bound glb.  If SCIPisEQ(glb, 0) (|glb| <= epsilon; 4561) the contribution vanishes, otherwise the entries
    val * glb are saved (4568-4577).  The column leaves the block by swap-with-last (4590-4600) and the position is examined again.  Returns
    (kept columns in the resulting block order, saved (row, col, val) lists in save order)."""
    cols, _ = _block_columns(blk)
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
    return (kept, np.concatenate(srow) if srow else e32, np.concatenate(scol) if scol else e32, np.concatenate(sval) if sval else f64)


def _marshal_blocks(node: NodeState, blocks):
    out = []
    probindex = node.columns.probindex
    e32, f64 = np.zeros(0, dtype=np.int32), np.zeros(0, dtype=np.float64)
    for blk in blocks:
        cols, (crow, ccol, cval) = _block_columns(blk)
        kept, frow, fcol, fval = fold_block(node, blk)
        var = np.array([probindex[j] for j in kept], dtype=np.int32)
        nnz = np.array([cols[j][0].size for j in kept], dtype=np.int32)
        row = np.concatenate([cols[j][0] for j in kept]) if kept else e32
        col = np.concatenate([cols[j][1] for j in kept]) if kept else e32
        val = np.concatenate([cols[j][2] for j in kept]) if kept else f64
        out.append(ws.Block(blk.dim, var, nnz, row, col, val, crow, ccol, cval, frow, fcol, fval))
    return out


# ------------------------------------------------------------------------------------------------------------------------------ B2 LP rows

def lp_rows(node: NodeState, n: int):
    """putLpDataInInterface (relax_sdp.c:769-958): one sdpi row per SCIP row with both sides; an infinite side stays SCIP's +-infinity
    (838-844: ``! SCIPisInfinity(scip, -rowlhs)`` => rowlhs -= constant, likewise rhs), coefficients with SCIPisZero (|v| <= epsilon) dropped
    (851), the column index is the sdpi index (= probindex)."""
    R = node.rows
    m = R.nrows
    if not (R.rhs.shape == R.constant.shape == (m,) and R.beg.shape == (m + 1,) and R.probindex.shape == R.val.shape
            and R.beg[0] == 0 and (m == 0 or R.beg[-1] == R.val.size) and np.all(np.diff(R.beg) >= 0)):
        raise NodeUnsupported("malformed_node_state", "LP row table is inconsistent")
    if R.val.size and (R.probindex.min() < 0 or R.probindex.max() >= n):
        raise NodeUnsupported("malformed_node_state", "LP row column index outside the active variables")
    if not (_finite(R.constant) and _finite(R.val) and not np.any(np.isnan(R.lhs)) and not np.any(np.isnan(R.rhs))):
        raise NodeUnsupported("malformed_node_state", "non-finite LP row data")
    inf, eps = node.infinity, node.epsilon
    lhs = np.where(-R.lhs >= inf, R.lhs, R.lhs - R.constant)
    rhs = np.where(R.rhs >= inf, R.rhs, R.rhs - R.constant)
    keep = ~((R.val <= eps) & (R.val >= -eps))
    rowid = np.repeat(np.arange(m), np.diff(R.beg))
    kept_per_row = np.bincount(rowid[keep], minlength=m) if m else np.zeros(0, dtype=np.int64)
    beg = np.concatenate([[0], np.cumsum(kept_per_row)[:-1]]) if m else np.zeros(0, dtype=np.int64)
    return dict(lhs=lhs, rhs=rhs, beg=beg, ind=R.probindex[keep], val=R.val[keep])


# ------------------------------------------------------------------------------------------------------------------------------ assemble

def assemble(node: NodeState) -> BackendModel:
    """B2 + B3 + B4: the immutable worker request for this node.  Pure function of ``node`` (the instance is immutable).  Raises NodeUnsupported."""
    n = _check_shapes(node)
    blocks = _blocks(node)
    _column_gate(node, n, blocks)
    if not (_finite(node.obj) and not np.any(np.isnan(node.lb)) and not np.any(np.isnan(node.ub)) and math.isfinite(node.epsilon)
            and math.isfinite(node.feastol) and math.isfinite(node.infinity)):
        raise NodeUnsupported("malformed_node_state", "non-finite objective, NaN bound or non-finite tolerance")
    if np.any(np.isnan(node.columns.glb)) or np.any(np.isnan(node.columns.gub)):
        raise NodeUnsupported("malformed_node_state", "NaN global bound")
    inf = node.infinity
    lb = np.where(node.lb <= -inf, -inf, node.lb)                  # values beyond SCIP's infinity are SCIP's infinity
    ub = np.where(node.ub >= inf, inf, node.ub)
    sdp_blocks = _marshal_blocks(node, blocks)
    lp = lp_rows(node, n)
    enforceslater = bool(-node.node_lowerbound >= inf)             # relax_sdp.c:4153: SCIPisInfinity(scip, -SCIPnodeGetLowerbound(node))
    payload = ws.encode_request(
        obj=node.obj, lb=lb, ub=ub, isint=node.is_integral.astype(np.uint32), blocks=sdp_blocks, lp=lp, enforceslater=enforceslater,
        clocktype=node.clocktype, infinity=inf, epsilon=node.epsilon, feastol=node.feastol,
        maxcoef=float(np.max(np.abs(node.obj))),                    # relax_sdp.c:4735-4745: max_j |SCIPvarGetObj| over SCIPgetVars
        params=dict(gaptol=node.feastol, sdpsolverfeastol=node.feastol), startsetting=ws.SETTING_UNSOLVED, allfixedprimalray=True)
    return BackendModel(payload=payload, digest=hashlib.sha256(payload).hexdigest())


# ------------------------------------------------------------------------------------------------------------------------------ interpret

def _res(status, bound=None, objective=None, x=None, reason="", prov=None):
    return RelaxResult(status=status, bound=bound, objective=objective, x_active=x, reason=reason, provenance=prov or {})


def interpret(raw: bytes, model: BackendModel, node: NodeState) -> RelaxResult:
    """The decision table 3.5 (relax_sdp.c:4214-4370), first match, on the RAW outcome ``raw`` (bytes of ``worker_solve.solve``).  Pure."""
    try:
        r, y = ws.decode_response(raw)
    except Exception as e:                                          # undecodable reply: nothing about the node is known
        return _res("failed", reason="malformed_raw", prov=dict(row="0b", detail=repr(e)[:200], model_digest=model.digest))
    prov = dict(model_digest=model.digest, path=r.get("path"), iterations=r.get("iterations"), sdpcalls=r.get("sdpcalls"),
                flags=dict(r.get("flags") or {}), acceptable=r.get("acceptable"), was_solved=r.get("was_solved"),
                solved_orig=r.get("solved_orig"), settings_used=r.get("settings_used"), stat_delta=r.get("stat_delta"),
                internal_status=r.get("internal_status"), wall_s=r.get("wall_s"), solve_wall_s=r.get("solve_wall_s"),
                calls=r.get("calls"), rows_unreadable=node.rows_unreadable, objforscip=r.get("objforscip"), objlb=r.get("objlb"))

    def done(row, status, **kw):
        prov["row"] = row
        return _res(status, prov=prov, **kw)

    if r.get("not_run"):                                            # calcRelax 4079-4087: timelimit <= 0 => DIDNOTRUN, no request
        return done("0a", "time_limit", reason="time_limit_nonpositive")
    if r.get("error"):                                              # any sdpi retcode != OKAY is SCIP_CALL abort => SCIP error (E1)
        prov["error"] = r["error"]
        return done("0b", "failed", reason="solver_error")
    f = r.get("flags") or {}
    inf = node.infinity
    incomplete = node.rows_unreadable > 0                           # B2 / O1: rows missing from the model => at most bound_only

    def kept_node_bound(reason):
        # an admissible bound that is not the solver's: the node's own, if it is finite; otherwise nothing
        nlb = node.node_lowerbound
        if -inf < nlb < inf:
            prov["kept_node_bound"] = True
            return done("B2", "bound_only", bound=float(nlb), reason=reason)
        return done("B2", "failed", reason="lp_row_unmapped")

    if r.get("acceptable"):
        if f.get("IsDualInfeasible"):                               # row 1: 4268-4279
            return kept_node_bound("lp_row_unmapped") if incomplete else done(1, "infeasible")
        if f.get("IsObjlimExc"):                                    # row 2: 4280-4287 (unreachable: OBJLIMIT = infinity)
            return kept_node_bound("lp_row_unmapped") if incomplete else done(2, "infeasible")
        if f.get("IsDualUnbounded"):                                # row 3: 4288-4296
            return done(3, "unbounded", bound=-math.inf)
        if f.get("IsPrimalFeasible") and f.get("IsDualFeasible"):   # row 4: 4297-4337
            obj = r.get("objforscip")
            if obj is None or y is None or y.shape != (len(node.active),):
                return done("4x", "failed", reason="malformed_raw")
            if not (isinstance(obj, float) and math.isfinite(obj)) or not bool(np.all(np.isfinite(y))):
                return done("4x", "failed", reason="non_finite_result")
            if incomplete:
                return done("4i", "bound_only", bound=float(obj), reason="lp_row_unmapped")
            return done(4, "optimal", bound=float(obj), objective=float(obj), x=tuple(float(v) for v in y))
        return done(5, "failed", reason="acceptable_unclassified")  # row 5: falls through, DIDNOTRUN
    if f.get("IsTimelimExc"):                                       # row 6: 4343-4347
        return done(6, "time_limit", reason="time_limit")
    objlb = r.get("objlb")
    if objlb is None:                                               # GetLowerObjbound was not called (cannot happen on this branch)
        return done("7x", "failed", reason="malformed_raw")
    if isinstance(objlb, float) and math.isnan(objlb):
        return done("7x", "failed", reason="non_finite_result")
    if not objlb >= inf:                                            # row 7: 4351-4357 (!SCIPisInfinity(objlb)), -inf included
        bound = -math.inf if objlb <= -inf else float(objlb)
        return done(7, "bound_only", bound=bound, reason="not_acceptable_bound")
    nlb = node.node_lowerbound                                      # objlb is SCIP infinity: use the node's own bound if there is one
    if not (-nlb >= inf) and nlb < inf:                             # row 8: 4358-4362 (NaN and +infinity are no bound)
        prov["kept_node_bound"] = True
        return done(8, "bound_only", bound=float(nlb), reason="kept_node_bound")
    return done(9, "failed", reason="no_bound_available")          # row 9: 4363-4368, SCIP_ERROR (E1)
