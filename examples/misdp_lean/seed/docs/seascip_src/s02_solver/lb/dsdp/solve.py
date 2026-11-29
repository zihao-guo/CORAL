"""Worker side of the SDP node-relaxation backend: solves ONE node relaxation through SCIP-SDP's own solver-interface layer (sdpi, DSDP
variant), compiled unmodified into ``native/libseasdpi.so`` and driven through ctypes.

This module imports NO seascip module (it is loaded BY FILE PATH in a worker process; contract obligation O7).  It needs only the standard
library and numpy.  Entry point::

    solve(payload: bytes, time_limit_s: float) -> bytes        # pure bytes in, bytes out, no pickle

The call order is exactly SCIP-SDP's relax_sdp.c (relaxInitSolSdp + relaxExecSdp + calcRelax):  SCIPsdpiCreate; merge of the folded constant
entries into A_0 (cons_sdp.c:4720); SCIPsdpiLoadSDP with an empty LP part (relax_sdp.c:709); the parameters of relax_sdp.c:4665-5043;
SCIPsdpiAddLPRows (891); SCIPsdpiChgBounds (945); SCIPsdpiChgObj (946); SCIPsdpiClockSetType (4149); SCIPsdpiSolve with no warm start (4169);
then the getters in the order of calcRelax (4214-4370), each ONLY on the branch where calcRelax calls it.  The result is the RAW outcome; the
decision (what the outcome means for SCIP) is ``backend.interpret``.

Encoding (``pack`` / ``unpack``).  A container: 8-byte magic, u64 header length, UTF-8 JSON header ({"meta": ..., "arrays": [[name, dtype, shape,
offset, nbytes], ...]}, keys sorted), zero padding to a multiple of 8, then the arrays as raw little-endian bytes, each starting on a multiple of
8.  Floats in the JSON header round-trip exactly (repr); NaN and +-Infinity are written as such.

Request meta:  v, nvars, nlp, blocks [{size, nvars}], infinity, epsilon, feastol, enforceslater, clocktype, startsetting, allfixedprimalray,
maxcoef, params {gaptol, sdpsolverfeastol, peninfeasadjust, usepresolving, usescaling, scaleobj, sdpinfo, nthreads, slatercheck, npenaltyincr}.
Request arrays: obj, lb, ub (float64, nvars), isint (uint32, nvars), lp_lhs, lp_rhs (nlp), lp_beg (int32, nlp), lp_ind (int32), lp_val; per block i:
b<i>.var (int32: sdpi index of each block variable), b<i>.nnz (int32: entries of each), b<i>.row, b<i>.col, b<i>.val (concatenated lower-triangle
entries of A_j), b<i>.crow, b<i>.ccol, b<i>.cval (the constant matrix A_0 as read from the instance, convention  sum_j A_j y_j - A_0 >= 0),
b<i>.frow, b<i>.fcol, b<i>.fval (the entries saved by folding fixed columns, merged into A_0 with scalar -1 by the compiled SdpVarfixer).

Response meta:  {"v": 1, "raw": {...}}, array ``y`` (float64, nvars) iff calcRelax reads it.  ``raw`` keys: see ``run``.
"""
from __future__ import annotations

import ctypes as C
import json
import os
import struct
import time

import numpy as np

MAGIC = b"SEASDPI1"
VERSION = 1

SCIP_OKAY = 1
SCIP_PARAMETERUNKNOWN = -12
# SCIP_SDPParam (type_sdpi.h)
PAR = dict(EPSILON=0, GAPTOL=1, FEASTOL=2, SDPSOLVERFEASTOL=3, OBJLIMIT=4, SDPINFO=5, SLATERCHECK=6, PENALTYPARAM=7, MAXPENALTYPARAM=8,
           NPENALTYINCR=9, LAMBDASTAR=10, NTHREADS=11, WARMSTARTPOGAP=12, PENINFEASADJUST=13, USEPRESOLVING=14, USESCALING=15, SCALEOBJ=16)
SETTING_UNSOLVED = -1                     # SCIP_SDPSOLVERSETTING_UNSOLVED
SETTING_PENALTY = 0                       # SCIP_SDPSOLVERSETTING_PENALTY

# SCIP-SDP's defaults (relax_sdp.c:60-110) that the request carries explicitly; ``gaptol`` and ``sdpsolverfeastol`` come with the request
# (``backend.assemble`` passes the node's feastol)
DEFAULT_PARAMS = dict(peninfeasadjust=1.1, usepresolving=0, usescaling=1, scaleobj=0, sdpinfo=0, nthreads=1, slatercheck=0, npenaltyincr=None)

HERE = os.path.dirname(os.path.abspath(__file__))
LIB_PATH = os.path.join(HERE, "native", "libseasdpi.so")

_P, _D, _I, _B = C.c_void_p, C.c_double, C.c_int, C.c_uint     # SCIP_Bool is unsigned int


# ------------------------------------------------------------------------------------------------------------------------------ container

_DTYPES = {"<f8": np.dtype("<f8"), "<i4": np.dtype("<i4"), "<u4": np.dtype("<u4"), "<i8": np.dtype("<i8")}


def _dtype_name(a: np.ndarray) -> str:
    name = a.dtype.newbyteorder("<").str
    if name not in _DTYPES:
        raise ValueError("unsupported array dtype %s" % a.dtype)
    return name


def pack(meta: dict, arrays: dict) -> bytes:
    """Container bytes for ``meta`` (JSON-able) and ``arrays`` ({name: ndarray}, insertion order kept)."""
    table, blobs, off = [], [], 0
    for name, a in arrays.items():
        a = np.ascontiguousarray(a)
        dt = _dtype_name(a)
        a = a.astype(_DTYPES[dt], copy=False)
        raw = a.tobytes()
        table.append([name, dt, list(a.shape), off, len(raw)])
        pad = (-len(raw)) % 8
        blobs.append(raw + b"\0" * pad)
        off += len(raw) + pad
    head = json.dumps({"meta": meta, "arrays": table}, sort_keys=True, separators=(",", ":"), allow_nan=True).encode("utf-8")
    hpad = (-(len(MAGIC) + 8 + len(head))) % 8
    return MAGIC + struct.pack("<Q", len(head)) + head + b"\0" * hpad + b"".join(blobs)


def unpack(buf: bytes):
    """(meta, {name: ndarray}) of a container; the arrays are private writable copies."""
    if not isinstance(buf, (bytes, bytearray, memoryview)) or bytes(buf[:len(MAGIC)]) != MAGIC:
        raise ValueError("not a SEASDPI container")
    (hl,) = struct.unpack("<Q", bytes(buf[len(MAGIC):len(MAGIC) + 8]))
    start = len(MAGIC) + 8
    head = json.loads(bytes(buf[start:start + hl]).decode("utf-8"))
    base = start + hl + ((-(start + hl)) % 8)
    arrays = {}
    for name, dt, shape, off, nbytes in head["arrays"]:
        n = int(np.prod(shape)) if shape else 1
        if base + off + nbytes > len(buf) or n * _DTYPES[dt].itemsize != nbytes:
            raise ValueError("container truncated or inconsistent at array %r" % name)
        arrays[name] = np.frombuffer(buf, dtype=_DTYPES[dt], count=n, offset=base + off).reshape(shape).copy()
    return head["meta"], arrays


# ------------------------------------------------------------------------------------------------------------------------------ request

class Block:
    """One PSD block in sdpi form (lower-triangle entries, convention  sum_j A_j y_j - A_0 >= 0)."""

    def __init__(self, size, var, nnz, row, col, val, crow, ccol, cval, frow=(), fcol=(), fval=()):
        self.size = int(size)
        self.var = np.ascontiguousarray(var, dtype=np.int32)
        self.nnz = np.ascontiguousarray(nnz, dtype=np.int32)
        self.row = np.ascontiguousarray(row, dtype=np.int32)
        self.col = np.ascontiguousarray(col, dtype=np.int32)
        self.val = np.ascontiguousarray(val, dtype=np.float64)
        self.crow = np.ascontiguousarray(crow, dtype=np.int32)
        self.ccol = np.ascontiguousarray(ccol, dtype=np.int32)
        self.cval = np.ascontiguousarray(cval, dtype=np.float64)
        self.frow = np.ascontiguousarray(frow, dtype=np.int32)
        self.fcol = np.ascontiguousarray(fcol, dtype=np.int32)
        self.fval = np.ascontiguousarray(fval, dtype=np.float64)
        if not (self.var.shape == self.nnz.shape and int(self.nnz.sum()) == self.row.size == self.col.size == self.val.size
                and self.crow.size == self.ccol.size == self.cval.size and self.frow.size == self.fcol.size == self.fval.size):
            raise ValueError("inconsistent block arrays")


class Request:
    def __init__(self, meta, arrays):
        self.meta, self.arrays = meta, arrays
        self.nvars = int(meta["nvars"])
        self.nlp = int(meta["nlp"])
        self.blocks = [Block(b["size"], *[arrays["b%d.%s" % (i, k)] for k in ("var", "nnz", "row", "col", "val", "crow", "ccol", "cval", "frow", "fcol", "fval")])
                       for i, b in enumerate(meta["blocks"])]


def encode_request(*, obj, lb, ub, isint, blocks=(), lp=None, enforceslater=False, clocktype=1, infinity=1e20, epsilon=1e-9, feastol,
                   maxcoef=None, params=None, startsetting=SETTING_UNSOLVED, allfixedprimalray=True) -> bytes:
    """Request bytes.  ``lp`` = dict(lhs, rhs, beg, ind, val) in sdpi's row convention (one row per SCIP row, beg has one entry per row)."""
    obj = np.ascontiguousarray(obj, dtype=np.float64)
    n = int(obj.size)
    p = dict(DEFAULT_PARAMS)
    p.update(params or {})
    lp = lp or dict(lhs=[], rhs=[], beg=[], ind=[], val=[])
    arrays = {"obj": obj, "lb": np.asarray(lb, dtype=np.float64), "ub": np.asarray(ub, dtype=np.float64),
              "isint": np.asarray(isint, dtype=np.uint32),
              "lp_lhs": np.asarray(lp["lhs"], dtype=np.float64), "lp_rhs": np.asarray(lp["rhs"], dtype=np.float64),
              "lp_beg": np.asarray(lp["beg"], dtype=np.int32), "lp_ind": np.asarray(lp["ind"], dtype=np.int32),
              "lp_val": np.asarray(lp["val"], dtype=np.float64)}
    if not (arrays["lb"].size == arrays["ub"].size == arrays["isint"].size == n):
        raise ValueError("obj / lb / ub / isint must have the same length")
    for i, b in enumerate(blocks):
        for k in ("var", "nnz", "row", "col", "val", "crow", "ccol", "cval", "frow", "fcol", "fval"):
            arrays["b%d.%s" % (i, k)] = getattr(b, k)
    meta = dict(v=VERSION, nvars=n, nlp=int(arrays["lp_lhs"].size), blocks=[dict(size=b.size, nvars=int(b.var.size)) for b in blocks],
                infinity=float(infinity), epsilon=float(epsilon), feastol=float(feastol), enforceslater=bool(enforceslater),
                clocktype=int(clocktype), startsetting=int(startsetting), allfixedprimalray=bool(allfixedprimalray),
                maxcoef=float(np.max(np.abs(obj)) if (maxcoef is None and n) else (0.0 if maxcoef is None else maxcoef)), params=p)
    return pack(meta, arrays)


def decode_request(payload: bytes) -> Request:
    meta, arrays = unpack(payload)
    if meta.get("v") != VERSION:
        raise ValueError("unsupported request version %r" % (meta.get("v"),))
    return Request(meta, arrays)


def decode_response(buf: bytes):
    """(raw dict, y ndarray or None)"""
    meta, arrays = unpack(buf)
    if meta.get("v") != VERSION:
        raise ValueError("unsupported response version %r" % (meta.get("v"),))
    return meta["raw"], arrays.get("y")


# ------------------------------------------------------------------------------------------------------------------------------ library

def _sig(lib, name, restype, *argtypes):
    f = getattr(lib, name)
    f.restype = restype
    f.argtypes = list(argtypes)
    return f


class _Lib:
    def __init__(self, path):
        self.path = path
        self.lib = lib = C.CDLL(path)
        self.create = _sig(lib, "seasdpi_create", _I, C.POINTER(_P), _I)
        self.sdpi_of = _sig(lib, "seasdpi_sdpi", _P, _P)
        self.free = _sig(lib, "seasdpi_free", C.c_longlong, C.POINTER(_P))
        self.merge_const = _sig(lib, "seasdpi_merge_const", _I, _P, _D, _I, _P, _P, _P, _D, _P, _P, _P, C.POINTER(_I), _I)
        self.LoadSDP = _sig(lib, "SCIPsdpiLoadSDP", _I, _P, _I, _P, _P, _P, _P, _I, _P, _P, _I, _P, _P, _P, _P, _I, _P, _P, _P, _P, _P,
                            _I, _P, _P, _I, _P, _P, _P, _B)
        self.AddLPRows = _sig(lib, "SCIPsdpiAddLPRows", _I, _P, _I, _P, _P, _I, _P, _P, _P)
        self.DelLPRows = _sig(lib, "SCIPsdpiDelLPRows", _I, _P, _I, _I)
        self.GetNLPRows = _sig(lib, "SCIPsdpiGetNLPRows", _I, _P, C.POINTER(_I))
        self.ChgBounds = _sig(lib, "SCIPsdpiChgBounds", _I, _P, _I, _P, _P, _P)
        self.ChgObj = _sig(lib, "SCIPsdpiChgObj", _I, _P, _I, _P, _P)
        self.Solve = _sig(lib, "SCIPsdpiSolve", _I, _P, _P, _P, _P, _P, _P, _P, _P, _P, _P, _I, _B, _D)
        self.SetRealpar = _sig(lib, "SCIPsdpiSetRealpar", _I, _P, _I, _D)
        self.SetIntpar = _sig(lib, "SCIPsdpiSetIntpar", _I, _P, _I, _I)
        self.ComputePenaltyparam = _sig(lib, "SCIPsdpiComputePenaltyparam", _I, _P, _D, C.POINTER(_D))
        self.ComputeMaxPenaltyparam = _sig(lib, "SCIPsdpiComputeMaxPenaltyparam", _I, _P, _D, C.POINTER(_D))
        self.DefaultNpenaltyIncr = _sig(lib, "SCIPsdpiGetDefaultSdpiSolverNpenaltyIncreases", _I)
        self.ClockSetType = _sig(lib, "SCIPsdpiClockSetType", None, _P, _I)
        self.Infinity = _sig(lib, "SCIPsdpiInfinity", _D, _P)
        for n in ("WasSolved", "SolvedOrig", "FeasibilityKnown", "IsPrimalInfeasible", "IsPrimalFeasible", "IsDualUnbounded", "IsDualInfeasible",
                  "IsDualFeasible", "IsObjlimExc", "IsTimelimExc", "IsOptimal", "IsAcceptable"):
            setattr(self, n, _sig(lib, "SCIPsdpi" + n, _B, _P))
        self.GetInternalStatus = _sig(lib, "SCIPsdpiGetInternalStatus", _I, _P)
        self.GetLowerObjbound = _sig(lib, "SCIPsdpiGetLowerObjbound", _I, _P, C.POINTER(_D))
        self.GetDualSol = _sig(lib, "SCIPsdpiGetDualSol", _I, _P, C.POINTER(_D), _P)
        self.GetIterations = _sig(lib, "SCIPsdpiGetIterations", _I, _P, C.POINTER(_I))
        self.GetSdpCalls = _sig(lib, "SCIPsdpiGetSdpCalls", _I, _P, C.POINTER(_I))
        self.GetTime = _sig(lib, "SCIPsdpiGetTime", _I, _P, C.POINTER(_D))
        self.SettingsUsed = _sig(lib, "SCIPsdpiSettingsUsed", _I, _P, C.POINTER(_I))
        self.GetStatistics = _sig(lib, "SCIPsdpiGetStatistics", _I, _P, C.POINTER(_I), C.POINTER(_I), C.POINTER(_I))


_LIB = None
_LOAD_INFO = {}


def _openblas_threads():
    """(threads before enforcing, threads now) of the OpenBLAS mapping the library resolved to; (None, None) if it cannot be queried."""
    try:
        ob = C.CDLL("libopenblas.so.0")           # already mapped by the library's dependency: dlopen returns the same mapping
        get = ob.openblas_get_num_threads
        get.restype = C.c_int
        before = get()
        if before != 1:
            ob.openblas_set_num_threads.argtypes = [C.c_int]
            ob.openblas_set_num_threads(1)
        return before, get()
    except (OSError, AttributeError):
        return None, None


def load_library(path=None) -> _Lib:
    """Loads libseasdpi.so once per process.  OPENBLAS_NUM_THREADS is FORCED to 1 before the first load (OpenBLAS reads it when its shared
    object is mapped; SDPSOLVERPAR NTHREADS is not applied by this build); afterwards the thread count is read back and, if some earlier load
    left it above 1, set to 1."""
    global _LIB
    if _LIB is None:
        os.environ["OPENBLAS_NUM_THREADS"] = "1"
        os.environ.setdefault("OMP_NUM_THREADS", "1")
        lib = _Lib(path or LIB_PATH)
        before, now = _openblas_threads()
        _LOAD_INFO.update(openblas_threads_at_load=before, openblas_threads=now)
        _LIB = lib
    return _LIB


# ------------------------------------------------------------------------------------------------------------------------------ one solve

class SdpiError(RuntimeError):
    def __init__(self, stage, rc):
        super().__init__("%s returned %d" % (stage, rc))
        self.stage, self.rc = stage, rc


def _ptr(a):
    return a.ctypes.data_as(_P) if a is not None and a.size else None


def _seg(a, offsets, k, itemsize):
    """address of the k-th segment of the concatenated array ``a`` (NULL for an empty segment)"""
    return None if offsets[k + 1] == offsets[k] else a.ctypes.data + int(offsets[k]) * itemsize


def _merge_constants(L, hh, req, blk):
    """A_0 of one block: the instance's constant entries with the folded entries merged in by SdpVarfixer (cons_sdp.c:4720-4721: origin =
    saved entries, originsorted = FALSE, scalar = -1.0, target memory = constnnonz + nfixednonz).  Always called (it also sorts A_0)."""
    nf, nc = blk.frow.size, blk.crow.size
    tmem = nc + nf
    trow = np.zeros(max(tmem, 1), dtype=np.int32)
    tcol = np.zeros(max(tmem, 1), dtype=np.int32)
    tval = np.zeros(max(tmem, 1), dtype=np.float64)
    trow[:nc], tcol[:nc], tval[:nc] = blk.crow, blk.ccol, blk.cval
    srow, scol, sval = blk.frow.copy(), blk.fcol.copy(), blk.fval.copy()
    tlen = _I(nc)
    rc = L.merge_const(hh, float(req.meta["epsilon"]), nf, _ptr(srow), _ptr(scol), _ptr(sval), -1.0, _ptr(trow), _ptr(tcol), _ptr(tval),
                       C.byref(tlen), tmem)
    if rc != SCIP_OKAY:
        raise SdpiError("MergeArrays", rc)
    n = tlen.value
    return trow[:n].copy(), tcol[:n].copy(), tval[:n].copy()


class _Call:
    """SCIP_CALL: anything but SCIP_OKAY (and, where relax_sdp.c tolerates it, SCIP_PARAMETERUNKNOWN) aborts the solve with an SdpiError"""

    @staticmethod
    def ok(stage, rc, allow_unknown=False):
        if rc == SCIP_OKAY or (allow_unknown and rc == SCIP_PARAMETERUNKNOWN):
            return rc
        raise SdpiError(stage, rc)


def _load_sdp(L, h, req, consts):
    nb = len(req.blocks)
    keep = []
    sizes = np.array([b.size for b in req.blocks], dtype=np.int32)
    nbv = np.array([b.var.size for b in req.blocks], dtype=np.int32)
    cnn = np.array([c[0].size for c in consts], dtype=np.int32)
    sdpnnonz = int(sum(int(b.nnz.sum()) for b in req.blocks))
    n_ = max(nb, 1)
    crow, ccol, cval, nvn, svar, srow, scol, sval = [(_P * n_)() for _ in range(8)]
    for i, blk in enumerate(req.blocks):
        crw, ccl, cvl = consts[i]
        if crw.size:
            crow[i], ccol[i], cval[i] = crw.ctypes.data, ccl.ctypes.data, cvl.ctypes.data
        keep += [crw, ccl, cvl]
        nk = blk.var.size
        offs = np.concatenate([[0], np.cumsum(blk.nnz, dtype=np.int64)])
        nvn[i] = blk.nnz.ctypes.data if nk else None
        svar[i] = blk.var.ctypes.data if nk else None
        rr, cc, vv = (_P * max(nk, 1))(), (_P * max(nk, 1))(), (_P * max(nk, 1))()
        for k in range(nk):
            rr[k], cc[k], vv[k] = _seg(blk.row, offs, k, 4), _seg(blk.col, offs, k, 4), _seg(blk.val, offs, k, 8)
        keep += [rr, cc, vv]
        srow[i], scol[i], sval[i] = C.cast(rr, _P).value, C.cast(cc, _P).value, C.cast(vv, _P).value
    keep += [sizes, nbv, cnn, crow, ccol, cval, nvn, svar, srow, scol, sval]
    a = req.arrays
    isint = a["isint"]
    # relax_sdp.c:709: SCIPsdpiLoadSDP(sdpi, nvars, obj, lb, ub, isintegral, nsdpblocks, sizes, nblockvars, sdpconstnnonz, nconstblocknonz,
    #   constrow, constcol, constval, sdpnnonz, nblockvarnonz, sdpvar, row, col, val, 0, NULL, NULL, 0, NULL, NULL, NULL, conflictinfeas)
    rc = L.LoadSDP(h, req.nvars, _ptr(a["obj"]), _ptr(a["lb"]), _ptr(a["ub"]), _ptr(isint), nb, _ptr(sizes), _ptr(nbv), int(cnn.sum()), _ptr(cnn),
                   C.cast(crow, _P), C.cast(ccol, _P), C.cast(cval, _P), sdpnnonz, C.cast(nvn, _P), C.cast(svar, _P), C.cast(srow, _P),
                   C.cast(scol, _P), C.cast(sval, _P), 0, None, None, 0, None, None, None, int(bool(req.meta["allfixedprimalray"])))
    _Call.ok("LoadSDP", rc)
    return keep


def _set_parameters(L, h, req):
    """relax_sdp.c:4665-5043 in this order; SCIP_PARAMETERUNKNOWN is tolerated for every optional parameter (the DSDP build has no
    USEPRESOLVING / USESCALING / SCALEOBJ), anything else aborts."""
    m, p = req.meta, req.meta["params"]
    unknown = []

    def real(name, v):
        if _Call.ok(name, L.SetRealpar(h, PAR[name], v), True) != SCIP_OKAY:
            unknown.append(name)

    def integer(name, v):
        if _Call.ok(name, L.SetIntpar(h, PAR[name], v), True) != SCIP_OKAY:
            unknown.append(name)

    real("GAPTOL", p["gaptol"])
    real("SDPSOLVERFEASTOL", p["sdpsolverfeastol"])
    real("EPSILON", m["epsilon"])
    real("FEASTOL", m["feastol"])
    pen = _D()
    _Call.ok("ComputePenaltyparam", L.ComputePenaltyparam(h, float(m["maxcoef"]), C.byref(pen)))      # relaxing/SDP/penaltyparam = -1 -> computed
    maxpen = _D()
    _Call.ok("ComputeMaxPenaltyparam", L.ComputeMaxPenaltyparam(h, pen.value, C.byref(maxpen)))        # relaxing/SDP/maxpenaltyparam = -1 -> computed
    integer("NPENALTYINCR", L.DefaultNpenaltyIncr() if p["npenaltyincr"] is None else int(p["npenaltyincr"]))
    real("PENINFEASADJUST", p["peninfeasadjust"])
    integer("USEPRESOLVING", int(p["usepresolving"]))
    integer("USESCALING", int(p["usescaling"]))
    integer("SCALEOBJ", int(p["scaleobj"]))
    integer("SDPINFO", int(p["sdpinfo"]))
    integer("NTHREADS", int(p["nthreads"]))
    integer("SLATERCHECK", int(p["slatercheck"]))
    real("OBJLIMIT", L.Infinity(h))
    return pen.value, maxpen.value, unknown


def _statistics(L, h):
    a, b, c = _I(), _I(), _I()
    _Call.ok("GetStatistics", L.GetStatistics(h, C.byref(a), C.byref(b), C.byref(c)))
    return [a.value, b.value, c.value]


def path_label(delta, was_solved, solved_orig, settings_used):
    """Which branch of SCIPsdpiSolve produced the outcome, from the statistics-counter delta of this solve (spike report, step 3):
    all-fixed (also when the SDP part is infeasible), infeasible-in-preprocessing, one-variable, penalty (SettingsUsed == penalty and not
    SolvedOrig; there is no SolvedWithPenalty getter), direct (DSDP on the original problem), unsolved."""
    ninf, nall, none = delta
    if nall:
        return "all-fixed"
    if ninf:
        return "infeasible-in-preprocessing"
    if none:
        return "one-variable"
    if not was_solved:
        return "unsolved"
    if settings_used == SETTING_PENALTY and not solved_orig:
        return "penalty"
    return "direct"


def run(req: Request, time_limit_s: float, guard_nonpositive: bool = True):
    """Drives the library for one request; returns (raw dict, y ndarray or None).

    raw keys:  not_run (None | "time_limit": calcRelax's `timelimit <= 0 -> DIDNOTRUN`, relax_sdp.c:4079-4087, no interface was created);
    error (None | {stage, rc}); was_solved, solved_orig, settings_used, stat_delta [ninfeasible, nallfixed, nonevarsdp], path, acceptable;
    flags {name: bool} (only those calcRelax reads on the taken branch, see below); objforscip, objlb (float | None = not read);
    iterations, sdpcalls, opttime, internal_status, time_limit_s, solve_wall_s, wall_s, parameters {penaltyparam, maxpenaltyparam, unknown},
    calls [getter names in call order].  Branches (relax_sdp.c:4214-4370):  acceptable -> IsDualInfeasible, IsObjlimExc, IsDualUnbounded,
    IsPrimalFeasible, IsDualFeasible, then GetDualSol (iff primal and dual feasible and none of the first three; also IsOptimal and
    IsPrimalInfeasible, which relax_sdp.c reads for a message and a warning);  not acceptable -> IsTimelimExc, GetLowerObjbound."""
    t_start = time.perf_counter()
    raw = dict(not_run=None, error=None, time_limit_s=float(time_limit_s))
    if guard_nonpositive and not (time_limit_s > 0.0):
        raw["not_run"] = "time_limit"
        raw["wall_s"] = time.perf_counter() - t_start
        return raw, None
    L = load_library()
    hh = _P()
    y_out = None
    _Call.ok("seasdpi_create", L.create(C.byref(hh), 1))
    h = L.sdpi_of(hh)
    calls = []
    keep = None
    try:
        try:
            consts = [_merge_constants(L, hh, req, b) for b in req.blocks]
            keep = _load_sdp(L, h, req, consts)
            pen, maxpen, unknown = _set_parameters(L, h, req)
            raw["parameters"] = dict(penaltyparam=pen, maxpenaltyparam=maxpen, unknown=unknown)
            a = req.arrays
            nlp = req.nlp
            n = _I()
            _Call.ok("GetNLPRows", L.GetNLPRows(h, C.byref(n)))          # relax_sdp.c:925: the old LP block is deleted
            if n.value > 0:
                _Call.ok("DelLPRows", L.DelLPRows(h, 0, n.value - 1))
            _Call.ok("AddLPRows", L.AddLPRows(h, nlp, _ptr(a["lp_lhs"]), _ptr(a["lp_rhs"]), int(a["lp_ind"].size), _ptr(a["lp_beg"]),
                                              _ptr(a["lp_ind"]), _ptr(a["lp_val"])))
            inds = np.arange(req.nvars, dtype=np.int32)
            _Call.ok("ChgBounds", L.ChgBounds(h, req.nvars, _ptr(inds), _ptr(a["lb"]), _ptr(a["ub"])))
            _Call.ok("ChgObj", L.ChgObj(h, req.nvars, _ptr(inds), _ptr(a["obj"])))
            L.ClockSetType(h, int(req.meta["clocktype"]))
            before = _statistics(L, h)
            t_solve = time.perf_counter()
            rc = L.Solve(h, None, None, None, None, None, None, None, None, None, int(req.meta["startsetting"]),
                         int(bool(req.meta["enforceslater"])), float(min(time_limit_s, 1e20)))
            raw["solve_wall_s"] = time.perf_counter() - t_solve
            _Call.ok("Solve", rc)
            after = _statistics(L, h)
            raw["stat_delta"] = [x - y for x, y in zip(after, before)]

            def flag(name):
                calls.append(name)
                return bool(getattr(L, name)(h))

            # always safe (no CHECK_IF_SOLVED in sdpi.c): WasSolved, SolvedOrig, SettingsUsed, GetStatistics, IsAcceptable, GetIterations, GetSdpCalls
            raw["was_solved"] = flag("WasSolved")
            raw["solved_orig"] = flag("SolvedOrig")
            used = _I()
            calls.append("SettingsUsed")
            _Call.ok("SettingsUsed", L.SettingsUsed(h, C.byref(used)))
            raw["settings_used"] = used.value
            raw["path"] = path_label(raw["stat_delta"], raw["was_solved"], raw["solved_orig"], raw["settings_used"])
            it, sc, tm = _I(), _I(), _D()
            calls += ["GetIterations", "GetSdpCalls", "GetTime"]
            _Call.ok("GetIterations", L.GetIterations(h, C.byref(it)))
            _Call.ok("GetSdpCalls", L.GetSdpCalls(h, C.byref(sc)))
            _Call.ok("GetTime", L.GetTime(h, C.byref(tm)))
            raw["iterations"], raw["sdpcalls"], raw["opttime"] = it.value, sc.value, tm.value
            raw["internal_status"] = int(L.GetInternalStatus(h))
            raw["acceptable"] = flag("IsAcceptable")
            flags = {}
            raw["flags"] = flags
            raw["objforscip"] = None
            raw["objlb"] = None
            if raw["acceptable"]:
                # solved (or decided in preprocessing): the CHECK_IF_SOLVED getters are valid from here on
                flags["IsPrimalInfeasible"] = flag("IsPrimalInfeasible")      # relax_sdp.c:4263 (a warning only)
                flags["IsDualInfeasible"] = flag("IsDualInfeasible")          # 4268
                flags["IsObjlimExc"] = flag("IsObjlimExc")                    # 4280
                flags["IsDualUnbounded"] = flag("IsDualUnbounded")            # 4288
                flags["IsPrimalFeasible"] = flag("IsPrimalFeasible")          # 4297
                flags["IsDualFeasible"] = flag("IsDualFeasible")
                if (not flags["IsDualInfeasible"] and not flags["IsObjlimExc"] and not flags["IsDualUnbounded"]
                        and flags["IsPrimalFeasible"] and flags["IsDualFeasible"]):
                    y = np.zeros(req.nvars, dtype=np.float64)
                    obj = _D()
                    calls.append("GetDualSol")
                    _Call.ok("GetDualSol", L.GetDualSol(h, C.byref(obj), _ptr(y) if y.size else None))
                    raw["objforscip"] = obj.value
                    y_out = y
                flags["IsOptimal"] = flag("IsOptimal")                        # 4311 (a message); FeasibilityKnown is read for the record
                flags["FeasibilityKnown"] = flag("FeasibilityKnown")
            else:
                flags["IsTimelimExc"] = flag("IsTimelimExc")
                if not flags["IsTimelimExc"]:
                    lbv = _D()
                    calls.append("GetLowerObjbound")
                    _Call.ok("GetLowerObjbound", L.GetLowerObjbound(h, C.byref(lbv)))
                    raw["objlb"] = lbv.value
        except SdpiError as e:
            raw["error"] = dict(stage=e.stage, rc=e.rc)
            y_out = None
        raw["calls"] = calls
    finally:
        left = L.free(C.byref(hh))
        raw["blockmem_left"] = int(left)
        del keep
    raw["wall_s"] = time.perf_counter() - t_start
    return raw, y_out


def solve(payload: bytes, time_limit_s: float) -> bytes:
    """Worker entry: request bytes in, response bytes out (see the module docstring).  A fresh interface per request."""
    req = decode_request(payload)
    raw, y = run(req, time_limit_s)
    return encode_response(raw, y)


def encode_response(raw: dict, y) -> bytes:
    arrays = {} if y is None else {"y": np.ascontiguousarray(y, dtype=np.float64)}
    return pack(dict(v=VERSION, raw=raw), arrays)
