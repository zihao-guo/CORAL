"""The node SDP service: solve the SDP relaxation of the CURRENT node and install the answer into SCIP the way SCIP-SDP's
relaxator does (relax_sdp.c:4214-4370).  Nothing happens unless a program calls it.

``solve(model, inst, worker, time_limit)`` -> ``NodeSdp``: the node description is read from SCIP (active transformed variables,
local and global bounds, ALL current LP rows after ``constructLP`` + ``SCIPflushLP``), the request is solved by SCIP-SDP's own
interface (DSDP, ``sdp.sdpi``) in the worker under ``min(time_limit, SCIP's time left)``.
``install(model, res, relax)`` -> the ``relaxexec`` result dict: CUTOFF (proven infeasible), SUCCESS with ``lowerbound`` and, for an
optimal answer, the relaxation solution (set only when SCIP's objective of that solution equals the solver's within 1e-9), or
DIDNOTRUN.  A result made at another node, or before the bounds or LP rows changed, is refused (DIDNOTRUN).

Units: ``bound`` is SCIP's internal node-bound value (transformed objective without offsets), the value ``relaxexec`` returns.
The solver's bound is TRUSTED, as in SCIP-SDP; the parent checks the final dual bound against the incumbent and the reference.
"""
from __future__ import annotations

import hashlib
import math
import os
from typing import NamedTuple, Optional

import numpy as np
from pyscipopt import SCIP_LPSOLSTAT, SCIP_RESULT, SCIP_STAGE

from sea_plugin import libscip
from sea_plugin.misdp.sdp import relaxation_protocol

OBJ_TOL = 1e-9              # two values of the same number: a float-identity guard, not an acceptance tolerance


class NodeSdp(NamedTuple):
    status: str                 # optimal | infeasible | unbounded | bound_only | failed | time_limit | unavailable
    bound: Optional[float]      # optimal: the objective; bound_only: a lower bound; unbounded: -inf; else None
    x: Optional[np.ndarray]     # optimal: the solution in instance variable order (read-only); else None
    reason: str
    stamp: tuple = ()           # (node, LP rows, bounds digest) the answer belongs to
    active: tuple = ()          # optimal: SCIP_VAR* of the active variables, in the order of ``x_active``; else ()
    x_active: Optional[np.ndarray] = None
    complete: bool = True       # every LP row was read


def _stamp(model) -> tuple:
    tv = model.getVars(transformed=True)
    h = hashlib.sha256(np.array([(v.getLbLocal(), v.getUbLocal()) for v in tv], dtype=np.float64).tobytes()).hexdigest()
    return model.getCurrentNode().getNumber(), model.getNLPRows(), h


def node_state(model, inst):
    """The ``NodeState`` of the focus node (``sdp.relaxation_protocol``) and the active variables."""
    scip = libscip.scip_ptr(model)
    tv_all = model.getVars(transformed=True)
    ptrs = [v.ptr() for v in tv_all]
    index = {p: k for k, p in enumerate(ptrs)}
    status, probindex, cglb, cgub = [], [], [], []
    for y in inst.y:
        tv = model.getTransformedVar(y)
        st, pi = tv.getStatus(), index.get(tv.ptr(), -1)
        if st in ("LOOSE", "COLUMN") and pi < 0:
            st = "UNKNOWN"
        status.append(st)
        probindex.append(pi if st in ("LOOSE", "COLUMN") else -1)
        cglb.append(tv.getLbGlobal())
        cgub.append(tv.getUbGlobal())
    lhs, rhs, const, beg, pidx, val, unreadable = libscip.read_lp_rows(scip, index)
    for a in (lhs, rhs, const, beg, pidx, val):         # fresh arrays of the final dtypes that nothing else holds: the table owns them, read-only
        a.setflags(write=False)
    node = model.getCurrentNode()
    return relaxation_protocol.NodeState.build(
        active=ptrs, obj=[v.getObj() for v in tv_all],
        lb=[v.getLbLocal() for v in tv_all], ub=[v.getUbLocal() for v in tv_all],
        is_integral=[v.isIntegral() for v in tv_all],
        columns=relaxation_protocol.ColumnTable.build(status, probindex, cglb, cgub), rows=relaxation_protocol.RowTable(lhs, rhs, const, beg, pidx, val),
        rows_unreadable=unreadable, epsilon=model.getParam("numerics/epsilon"), feastol=model.getParam("numerics/feastol"),
        infinity=model.infinity(), clocktype=model.getParam("timing/clocktype"), node_lowerbound=node.getLowerbound(),
        instance=inst)


def solve(model, inst, worker, time_limit: Optional[float]) -> NodeSdp:
    def end(status, reason, **kw):
        return NodeSdp(status, kw.pop("bound", None), kw.pop("x", None), reason, **kw)

    if model.getStage() != SCIP_STAGE.SOLVING or model.inProbing():
        return end("unavailable", "not_solving_or_probing")
    left = model.getParam("limits/time") - model.getSolvingTime()
    limit = left if time_limit is None else min(float(time_limit), left)
    if not limit > 0:
        return end("time_limit", "no_time_left")
    # SCIP-SDP constructs and flushes the LP (relax_sdp.c:4440-4451); a solved LP is already constructed and flushed, and
    # flushing it again could mark it unsolved, so only an unsolved LP is constructed and flushed.
    if model.getLPSolstat() == SCIP_LPSOLSTAT.NOTSOLVED:
        if model.constructLP():
            return end("infeasible", "construct_lp_cutoff", stamp=_stamp(model))
        libscip.flush_lp(libscip.scip_ptr(model))
    stamp = _stamp(model)
    node = node_state(model, inst)
    if not os.path.isfile(relaxation_protocol.ws.LIB_PATH):                 # (``problem_descriptor.library_problem`` says why, once per process)
        return end("unavailable", "backend_unavailable", stamp=stamp)
    try:
        request = relaxation_protocol.assemble(node)
    except relaxation_protocol.NodeUnsupported as e:
        return end("unavailable", reason=str(e), stamp=stamp)
    kind, raw = worker.solve(request, limit)
    if kind != "ok":
        return end(kind, raw, stamp=stamp)
    res = relaxation_protocol.interpret(raw, node)
    common = dict(stamp=stamp, complete=not node.rows_unreadable)
    if res.status != "optimal":
        return end(res.status, res.reason, bound=res.bound, **common)
    xa = np.asarray(res.x_active, dtype=np.float64)
    cols = node.columns
    x = np.array([xa[cols.probindex[j]] if s in ("LOOSE", "COLUMN") else cols.glb[j] for j, s in enumerate(cols.status)])
    x.flags.writeable = False
    return end("optimal", "", bound=res.bound, x=x, x_active=xa, active=node.active, **common)


def install(model, res: NodeSdp, relax) -> dict:
    """The ``relaxexec`` result for ``res`` (call it from the very ``relaxexec`` that solved, after nothing changed)."""
    if not res.stamp or res.stamp != _stamp(model):
        return {"result": SCIP_RESULT.DIDNOTRUN}
    if res.status == "infeasible" and res.complete:
        return {"result": SCIP_RESULT.CUTOFF}
    if res.status == "unbounded":
        return {"result": SCIP_RESULT.SUCCESS, "lowerbound": -model.infinity()}
    if res.status not in ("optimal", "bound_only") or res.bound is None or not res.bound < math.inf:
        return {"result": SCIP_RESULT.DIDNOTRUN}
    bound = max(res.bound, -model.infinity())
    if res.status == "optimal" and res.complete:
        scip = libscip.scip_ptr(model)
        libscip.install_relax_sol(scip, libscip.find_relax(scip, relax.name), res.active, res.x_active,
                               lambda obj: abs(obj - bound) <= OBJ_TOL)
    return {"result": SCIP_RESULT.SUCCESS, "lowerbound": bound}
