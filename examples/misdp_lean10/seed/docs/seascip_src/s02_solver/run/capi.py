"""The few libscip calls PySCIPOpt 6.1 does not expose, through ctypes on the very library image PySCIPOpt loaded.

Used by the services (``run.services``), the entry (``run.main``) and, for a problem type, its handlers and node relaxation
(``constraint.handler``, ``lb.node``).  A call made outside the SOLVING stage, or with a bad pointer, crashes the process instead
of failing (docs/notes/relaxsol_toy_report.md), so every caller checks the stage first and passes only pointers it got from SCIP
in the same callback.  Nothing here changes SCIP state except ``flush_lp``, ``install_relax_sol`` and ``add_extern_cand``.

``SCIP*`` comes from the model's capsule, ``SCIP_VAR*`` from ``Variable.ptr()`` of a TRANSFORMED variable, ``SCIP_RELAX*`` from
``SCIPfindRelax``.
"""
from __future__ import annotations

import ctypes
import functools
import math
from ctypes import POINTER, byref, c_char_p, c_double, c_int, c_uint, c_void_p
from typing import Callable, Optional, Sequence, Tuple

import numpy as np

SCIP_OKAY = 1
SONAME = "libscip.so.10.0"
PLUGIN_KINDS = ("Conshdlr", "Heur", "Sepa", "Prop", "Branchrule", "Relax", "Eventhdlr", "Presol", "Nodesel", "Cutsel",
                "Pricer", "Reader")   # every kind a program can include (Benders: SCIPgetNBenders breaks the name pattern; unused)


class CapiError(RuntimeError):
    """A libscip call returned an error code (or was refused before the call)."""


@functools.lru_cache(maxsize=1)
def _lib():
    """The libscip PySCIPOpt already loaded (dlopen by SONAME returns the loaded image), with the signatures of this module."""
    lib = ctypes.CDLL(SONAME)
    sigs = {
        "SCIPflushLP": (c_int, [c_void_p]),
        "SCIPfindRelax": (c_void_p, [c_void_p, c_char_p]),
        "SCIPcreateSol": (c_int, [c_void_p, POINTER(c_void_p), c_void_p]),
        "SCIPsetSolVals": (c_int, [c_void_p, c_void_p, c_int, POINTER(c_void_p), POINTER(c_double)]),
        "SCIPgetSolTransObj": (c_double, [c_void_p, c_void_p]),
        "SCIPfreeSol": (c_int, [c_void_p, POINTER(c_void_p)]),
        "SCIPsetRelaxSolValsSol": (c_int, [c_void_p, c_void_p, c_void_p, c_uint]),
        "SCIPisRelaxSolValid": (c_uint, [c_void_p]),
        "SCIPgetLPRowsData": (c_int, [c_void_p, POINTER(POINTER(c_void_p)), POINTER(c_int)]),
        "SCIPgetLPColsData": (c_int, [c_void_p, POINTER(POINTER(c_void_p)), POINTER(c_int)]),
        "SCIProwGetLhs": (c_double, [c_void_p]),
        "SCIProwGetRhs": (c_double, [c_void_p]),
        "SCIProwGetConstant": (c_double, [c_void_p]),
        "SCIProwGetNNonz": (c_int, [c_void_p]),
        "SCIProwGetCols": (POINTER(c_void_p), [c_void_p]),
        "SCIProwGetVals": (POINTER(c_double), [c_void_p]),
        "SCIPcolGetVar": (c_void_p, [c_void_p]),
        "SCIPvarGetProbindex": (c_int, [c_void_p]),
        "SCIPvarGetStatus": (c_int, [c_void_p]),
        "SCIPvarGetLbLocal": (c_double, [c_void_p]),
        "SCIPvarGetUbLocal": (c_double, [c_void_p]),
        "SCIPvarIsIntegral": (c_uint, [c_void_p]),
        "SCIPgetProbvarSum": (c_int, [c_void_p, POINTER(c_void_p), POINTER(c_double), POINTER(c_double)]),
        "SCIPaddExternBranchCand": (c_int, [c_void_p, c_void_p, c_double, c_double]),
        "SCIPgetExternBranchCands": (c_int, [c_void_p, POINTER(POINTER(c_void_p)), POINTER(POINTER(c_double)),
                                             POINTER(POINTER(c_double)), POINTER(c_int), c_void_p, c_void_p, c_void_p, c_void_p]),
        "SCIPgetRelaxSolVal": (c_double, [c_void_p, c_void_p]),
        "SCIPvarGetLbGlobal": (c_double, [c_void_p]),
        "SCIPvarGetUbGlobal": (c_double, [c_void_p]),
    }
    for kind in PLUGIN_KINDS:
        sigs[f"SCIPgetN{kind}s"] = (c_int, [c_void_p])
        sigs[f"SCIPget{kind}s"] = (POINTER(c_void_p), [c_void_p])
        sigs[f"SCIP{kind.lower()}GetName"] = (c_char_p, [c_void_p])
    for name, (res, args) in sigs.items():
        fn = getattr(lib, name)
        fn.restype, fn.argtypes = res, args
    return lib


def scip_ptr(model) -> int:
    """``SCIP*`` of a PySCIPOpt model."""
    cap = ctypes.pythonapi.PyCapsule_GetPointer
    cap.restype, cap.argtypes = c_void_p, [ctypes.py_object, c_char_p]
    p = cap(model.to_ptr(False), b"scip")
    if not p:
        raise CapiError("the model has no SCIP pointer")
    return int(p)


def _ok(rc: int, what: str) -> None:
    if rc != SCIP_OKAY:
        raise CapiError(f"{what} returned the SCIP return code {rc}")


def flush_lp(scip: int) -> None:
    """``SCIPflushLP`` (pyscipopt 6.1 has none): the LP rows and columns are in the LP solver's form before they are read."""
    _ok(_lib().SCIPflushLP(scip), "SCIPflushLP")


def find_relax(scip: int, name: str) -> int:
    p = _lib().SCIPfindRelax(scip, name.encode())
    if not p:
        raise CapiError(f"relaxator {name!r} is not included")
    return int(p)


def install_relax_sol(scip: int, relax: int, var_ptrs: Sequence[int], values: np.ndarray,
                      accept: Optional[Callable[[float], bool]] = None, includeslp: bool = True) -> Tuple[float, bool]:
    """Build a transformed SCIP solution with ``values`` on ``var_ptrs`` (SCIP's active variables, ``SCIPgetVars`` order), read its
    transformed objective (``SCIPgetSolTransObj``, the value ``SCIPsetRelaxSolValsSol`` caches) and, when ``accept(objective)`` allows
    (default: always), set it as the relaxation solution (``SCIPsetRelaxSolValsSol``: clears the old one, marks it valid).  Returns
    ``(objective, installed)``.  The solution object is freed in every case."""
    lib, n = _lib(), len(var_ptrs)
    vals = np.ascontiguousarray(values, dtype=np.float64)
    if vals.shape != (n,):
        raise CapiError("install_relax_sol: values and variables disagree")
    sol = c_void_p()
    _ok(lib.SCIPcreateSol(scip, byref(sol), None), "SCIPcreateSol")
    try:
        vp = (c_void_p * n)(*[int(p) for p in var_ptrs])
        _ok(lib.SCIPsetSolVals(scip, sol, n, vp, vals.ctypes.data_as(POINTER(c_double))), "SCIPsetSolVals")
        obj = float(lib.SCIPgetSolTransObj(scip, sol))
        if accept is not None and not accept(obj):
            return obj, False
        _ok(lib.SCIPsetRelaxSolValsSol(scip, relax, sol, 1 if includeslp else 0), "SCIPsetRelaxSolValsSol")
        return obj, True
    finally:
        lib.SCIPfreeSol(scip, byref(sol))


def read_lp_rows(scip: int, probindex_of: dict):
    """All current LP rows, after ``constructLP`` + ``flush_lp``: ``(lhs, rhs, constant, beg, probindex, val, unreadable)``.

    ``probindex_of`` maps ``SCIP_VAR*`` -> index in ``SCIPgetVars`` order.  A row that cannot be read or mapped (a column whose variable
    is not an active one, a non-finite coefficient or constant, NaN sides) is left out and counted in ``unreadable``; the rows kept are
    complete (every nonzero of a kept row is mapped).  Coefficients are returned as SCIP holds them, zero or tiny ones included."""
    lib = _lib()
    rows, nrows = POINTER(c_void_p)(), c_int()
    _ok(lib.SCIPgetLPRowsData(scip, byref(rows), byref(nrows)), "SCIPgetLPRowsData")
    cols, ncols = POINTER(c_void_p)(), c_int()
    _ok(lib.SCIPgetLPColsData(scip, byref(cols), byref(ncols)), "SCIPgetLPColsData")
    col_probindex = {}
    for k in range(ncols.value):
        v = lib.SCIPcolGetVar(cols[k])
        if v:
            pi = probindex_of.get(int(v))
            if pi is not None:
                col_probindex[int(cols[k])] = pi
    lhs, rhs, const, beg, pidx, val = [], [], [], [0], [], []
    unreadable = 0
    for r in range(nrows.value):
        row = rows[r]
        try:
            nnz = int(lib.SCIProwGetNNonz(row))
            if nnz < 0:
                raise CapiError("negative row length")
            lo, hi, cst = float(lib.SCIProwGetLhs(row)), float(lib.SCIProwGetRhs(row)), float(lib.SCIProwGetConstant(row))
            cp, vp = lib.SCIProwGetCols(row), lib.SCIProwGetVals(row)
            idx, vv = [], []
            for k in range(nnz):
                c = int(cp[k])
                pi = col_probindex.get(c)
                if pi is None:                                  # a column that is not an LP column: its variable decides
                    v = lib.SCIPcolGetVar(c)
                    pi = probindex_of.get(int(v)) if v else None
                    if pi is None:
                        raise CapiError("row column is not an active variable")
                idx.append(pi)
                vv.append(float(vp[k]))
            if math.isnan(lo) or math.isnan(hi) or not math.isfinite(cst) or not all(math.isfinite(x) for x in vv):
                raise CapiError("non-finite row data")
        except (CapiError, ValueError, OverflowError):
            unreadable += 1
            continue
        lhs.append(lo)
        rhs.append(hi)
        const.append(cst)
        pidx.extend(idx)
        val.extend(vv)
        beg.append(len(pidx))
    return (np.array(lhs, dtype=np.float64), np.array(rhs, dtype=np.float64), np.array(const, dtype=np.float64),
            np.array(beg, dtype=np.int64), np.array(pidx, dtype=np.int64), np.array(val, dtype=np.float64), unreadable)


# ------------------------------------------------------------------------------------------------------------------ variables

def probvar_sum(scip: int, var: int) -> Tuple[int, float, float]:
    """``SCIPgetProbvarSum``: the active variable ``a`` and ``scalar``, ``constant`` with ``var = scalar * a + constant``."""
    p, s, c = c_void_p(var), c_double(1.0), c_double(0.0)
    _ok(_lib().SCIPgetProbvarSum(scip, byref(p), byref(s), byref(c)), "SCIPgetProbvarSum")
    return (int(p.value) if p.value else 0), float(s.value), float(c.value)


def var_bounds(var: int, local: bool = True) -> Tuple[float, float]:
    lib = _lib()
    if local:
        return float(lib.SCIPvarGetLbLocal(var)), float(lib.SCIPvarGetUbLocal(var))
    return float(lib.SCIPvarGetLbGlobal(var)), float(lib.SCIPvarGetUbGlobal(var))


def var_is_integral(var: int) -> bool:
    return bool(_lib().SCIPvarIsIntegral(var))


def relax_sol_val(scip: int, var: int) -> float:
    """``SCIPgetRelaxSolVal``: the relaxation solution value of any problem variable (aggregations resolved)."""
    return float(_lib().SCIPgetRelaxSolVal(scip, var))


# ------------------------------------------------------------------------------------------------------------------ branching

def add_extern_cand(scip: int, var: int, score: float, solval: float) -> None:
    _ok(_lib().SCIPaddExternBranchCand(scip, var, float(score), float(solval)), "SCIPaddExternBranchCand")


def extern_cands(scip: int) -> list:
    """[(SCIP_VAR*, solval, score)] of the external branching candidates of the current enforcement round."""
    vp, sp, cp, n = POINTER(c_void_p)(), POINTER(c_double)(), POINTER(c_double)(), c_int()
    _ok(_lib().SCIPgetExternBranchCands(scip, byref(vp), byref(sp), byref(cp), byref(n), None, None, None, None),
        "SCIPgetExternBranchCands")
    return [(int(vp[k]), float(sp[k]), float(cp[k])) for k in range(n.value)]


# ------------------------------------------------------------------------------------------------------------------ plugins

def plugin_names(scip: int) -> dict:
    """{kind: [name, ...]} of every plugin included in SCIP (kinds: ``PLUGIN_KINDS``)."""
    lib, out = _lib(), {}
    for kind in PLUGIN_KINDS:
        n = int(getattr(lib, f"SCIPgetN{kind}s")(scip))
        arr = getattr(lib, f"SCIPget{kind}s")(scip)
        get = getattr(lib, f"SCIP{kind.lower()}GetName")
        out[kind] = [get(arr[k]).decode() for k in range(n)]
    return out
