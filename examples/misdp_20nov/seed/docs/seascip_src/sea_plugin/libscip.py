"""The few libscip calls PySCIPOpt 6.1 does not expose, through ctypes on the very library image PySCIPOpt loaded.

Used by the services (``services``), the harness and, for a problem type, its handlers and node relaxation
(``misdp.psd_handler``, ``misdp.sdp.node_relaxation``).  A call made outside the SOLVING stage, or with a bad pointer, crashes the process instead
of failing (libscip's stage checks are compiled out), so every caller checks the stage first and passes only pointers it got from SCIP
in the same callback.  Nothing here changes SCIP state except ``flush_lp``, ``install_relax_sol`` and ``add_extern_cand``.  ``version`` is no ctypes call: the one text of the
SCIP version that the solver report and the evaluation identity share, from PySCIPOpt's own getters.

``SCIP*`` comes from the model's capsule, ``SCIP_VAR*`` from ``Variable.ptr()`` of a TRANSFORMED variable, ``SCIP_RELAX*`` from
``SCIPfindRelax``.
"""
from __future__ import annotations

import ctypes
import functools
import math
import os
from ctypes import POINTER, byref, c_char_p, c_double, c_int, c_uint, c_void_p
from typing import Callable, Sequence, Tuple

import numpy as np

SCIP_OKAY = 1
SONAME = "libscip.so.10.1"
PLUGIN_KINDS = ("Conshdlr", "Heur", "Sepa", "Prop", "Branchrule", "Relax", "Eventhdlr", "Presol", "Nodesel", "Cutsel",
                "Pricer", "Reader", "IISfinder", "Bender")   # every kind PySCIPOpt 6.1 includes that libscip can list; NOT listed: Benderscut (a list per Benders)


# the name function of the kind Bender does not follow ``SCIP<kind>GetName``
def _getter_name(kind):
    return "SCIPbendersGetName" if kind == "Bender" else f"SCIP{kind.lower()}GetName"


class CapiError(RuntimeError):
    """A libscip call returned an error code (or was refused before the call)."""


def loaded_image() -> str:
    """The file of the libscip that PySCIPOpt loaded, from ``/proc/self/maps`` (a conda build links ``libscip.so.10.1.x``, a wheel its own
    ``libscip-<hash>.so.10.1``); the SONAME if the maps do not show it.  Calling another image than the one that made the ``SCIP*`` crashes."""
    try:
        with open("/proc/self/maps", encoding="utf-8") as f:
            for line in f:
                path = line.rsplit(None, 1)[-1]
                name = os.path.basename(path)
                if name.startswith("libscip") and not name.startswith("libscipy") and ".so" in name and os.path.isabs(path):
                    return path
    except OSError:
        pass
    return SONAME


@functools.lru_cache(maxsize=1)
def _lib():
    """The libscip PySCIPOpt already loaded (dlopen of the file of ``loaded_image`` returns the loaded image), with the signatures of this module."""
    lib = ctypes.CDLL(loaded_image())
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
        "SCIPvarGetLbLocal": (c_double, [c_void_p]),
        "SCIPvarGetUbLocal": (c_double, [c_void_p]),
        "SCIPvarIsIntegral": (c_uint, [c_void_p]),
        "SCIPgetProbvarSum": (c_int, [c_void_p, POINTER(c_void_p), POINTER(c_double), POINTER(c_double)]),
        "SCIPaddExternBranchCand": (c_int, [c_void_p, c_void_p, c_double, c_double]),
        "SCIPgetExternBranchCands": (c_int, [c_void_p, POINTER(POINTER(c_void_p)), POINTER(POINTER(c_double)),
                                             POINTER(POINTER(c_double)), POINTER(c_int), c_void_p, c_void_p, c_void_p, c_void_p]),
        "SCIPgetRelaxSolVal": (c_double, [c_void_p, c_void_p]),
    }
    for kind in PLUGIN_KINDS:
        sigs[f"SCIPgetN{kind}s"] = (c_int, [c_void_p])
        sigs[f"SCIPget{kind}s"] = (POINTER(c_void_p), [c_void_p])
        sigs[_getter_name(kind)] = (c_char_p, [c_void_p])
    for name, (res, args) in sigs.items():
        fn = getattr(lib, name)
        fn.restype, fn.argtypes = res, args
    return lib


def scip_ptr(model) -> int:
    """``SCIP*`` of a PySCIPOpt model: the pointer of the ``"scip"`` capsule of ``model.to_ptr(False)`` (an int; ``ValueError`` when the model has none)."""
    cap = ctypes.pythonapi.PyCapsule_GetPointer
    cap.restype, cap.argtypes = c_void_p, [ctypes.py_object, c_char_p]
    return cap(model.to_ptr(False), b"scip")


def version(model) -> str:
    """The SCIP version of the library PySCIPOpt loaded, ``major.minor.tech``, as ``model`` reports it."""
    return f"{model.getMajorVersion()}.{model.getMinorVersion()}.{model.getTechVersion()}"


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
    return p


def install_relax_sol(scip: int, relax: int, var_ptrs: Sequence[int], values: np.ndarray, accept: Callable[[float], bool]) -> None:
    """Build a transformed SCIP solution with ``values`` on ``var_ptrs`` (SCIP's active variables, ``SCIPgetVars`` order), read its
    transformed objective (``SCIPgetSolTransObj``, the value ``SCIPsetRelaxSolValsSol`` caches) and, when ``accept(objective)`` allows,
    set it as the relaxation solution (``SCIPsetRelaxSolValsSol``: clears the old one, marks it valid).  The solution object is freed in
    every case."""
    lib, n = _lib(), len(var_ptrs)
    vals = np.ascontiguousarray(values, dtype=np.float64)
    if vals.shape != (n,):
        raise CapiError("install_relax_sol: values and variables disagree")
    sol = c_void_p()
    _ok(lib.SCIPcreateSol(scip, byref(sol), None), "SCIPcreateSol")
    try:
        vp = (c_void_p * n)(*var_ptrs)
        _ok(lib.SCIPsetSolVals(scip, sol, n, vp, vals.ctypes.data_as(POINTER(c_double))), "SCIPsetSolVals")
        obj = lib.SCIPgetSolTransObj(scip, sol)
        if accept(obj):
            _ok(lib.SCIPsetRelaxSolValsSol(scip, relax, sol, 1), "SCIPsetRelaxSolValsSol")
    finally:
        lib.SCIPfreeSol(scip, byref(sol))


def read_lp_rows(scip: int, probindex_of: dict):
    """All current LP rows, after ``constructLP`` + ``flush_lp``: ``(lhs, rhs, constant, beg, probindex, val, unreadable)``, ``unreadable`` whether a row was left out.

    ``probindex_of`` maps ``SCIP_VAR*`` -> index in ``SCIPgetVars`` order.  A row that cannot be read or mapped (a column whose variable
    is not an active one, a non-finite coefficient or constant, NaN sides) is left out and ``unreadable`` is set; the rows kept are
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
            pi = probindex_of.get(v)
            if pi is not None:
                col_probindex[cols[k]] = pi
    lhs, rhs, const, beg, pidx, val = [], [], [], [0], [], []
    unreadable = False
    for r in range(nrows.value):
        row = rows[r]
        try:
            nnz = lib.SCIProwGetNNonz(row)
            if nnz < 0:
                raise CapiError("negative row length")
            lo, hi, cst = lib.SCIProwGetLhs(row), lib.SCIProwGetRhs(row), lib.SCIProwGetConstant(row)
            cp, vp = lib.SCIProwGetCols(row), lib.SCIProwGetVals(row)
            idx, vv = [], []
            for k in range(nnz):
                c = int(cp[k])
                pi = col_probindex.get(c)
                if pi is None:                                  # a column that is not an LP column: its variable decides
                    v = lib.SCIPcolGetVar(c)
                    pi = probindex_of.get(v) if v else None
                    if pi is None:
                        raise CapiError("row column is not an active variable")
                idx.append(pi)
                vv.append(vp[k])
            if math.isnan(lo) or math.isnan(hi) or not math.isfinite(cst) or not all(math.isfinite(x) for x in vv):
                raise CapiError("non-finite row data")
        except (CapiError, ValueError, OverflowError):
            unreadable = True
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
    return p.value or 0, s.value, c.value


def var_bounds(var: int) -> Tuple[float, float]:
    lib = _lib()
    return lib.SCIPvarGetLbLocal(var), lib.SCIPvarGetUbLocal(var)


def var_is_integral(var: int) -> bool:
    return bool(_lib().SCIPvarIsIntegral(var))


def relax_sol_val(scip: int, var: int) -> float:
    """``SCIPgetRelaxSolVal``: the relaxation solution value of any problem variable (aggregations resolved)."""
    return _lib().SCIPgetRelaxSolVal(scip, var)


# ------------------------------------------------------------------------------------------------------------------ branching

def add_extern_cand(scip: int, var: int, solval: float) -> None:
    """``SCIPaddExternBranchCand`` with the score 1.0 (every candidate of the PSD handler has the same)."""
    _ok(_lib().SCIPaddExternBranchCand(scip, var, 1.0, solval), "SCIPaddExternBranchCand")


def extern_cands(scip: int) -> list:
    """[(SCIP_VAR*, solval)] of the external branching candidates of the current enforcement round (the scores that SCIP also returns are not read)."""
    vp, sp, n = POINTER(c_void_p)(), POINTER(c_double)(), c_int()
    _ok(_lib().SCIPgetExternBranchCands(scip, byref(vp), byref(sp), None, byref(n), None, None, None, None),
        "SCIPgetExternBranchCands")
    return [(vp[k], sp[k]) for k in range(n.value)]


# ------------------------------------------------------------------------------------------------------------------ plugins

def plugin_names(scip: int) -> dict:
    """{kind: [name, ...]} of every plugin included in SCIP (kinds: ``PLUGIN_KINDS``)."""
    lib, out = _lib(), {}
    for kind in PLUGIN_KINDS:
        n = getattr(lib, f"SCIPgetN{kind}s")(scip)
        arr = getattr(lib, f"SCIPget{kind}s")(scip)
        get = getattr(lib, _getter_name(kind))
        out[kind] = [get(arr[k]).decode() for k in range(n)]
    return out
