"""Worker side of the SDP node-relaxation backend: solves ONE node relaxation through SCIP-SDP's own solver-interface layer (sdpi, DSDP
variant), compiled unmodified into ``seasdpi/libseasdpi.so`` and driven through ctypes.

This module imports no module of ``sea_plugin`` (it is loaded BY FILE PATH in a worker process).  It needs only the standard
library and numpy.  Entry point::

    solve(payload: bytes, time_limit_s: float) -> bytes        # pure bytes in, bytes out, no pickle

The call order is SCIP-SDP's relax_sdp.c (relaxInitSolSdp + relaxExecSdp + calcRelax):  SCIPsdpiCreate; merge of the folded constant
entries into A_0 (cons_sdp.c:4720); SCIPsdpiLoadSDP with an empty LP part (relax_sdp.c:709); the parameters of relax_sdp.c:4665-5043 that change
anything in this build (the DSDP interface starts with SDPINFO, SLATERCHECK and the objective limit at the values relax_sdp.c sets, never reads
NTHREADS (OPENBLAS is not defined) and does not know USEPRESOLVING, USESCALING and SCALEOBJ); SCIPsdpiAddLPRows (891); SCIPsdpiClockSetType (4149);
SCIPsdpiSolve with no warm start (4169); then the getters in the order of calcRelax (4214-4370), each ONLY on the branch where calcRelax calls it.
SCIPsdpiChgBounds and SCIPsdpiChgObj (945, 946) are not called: LoadSDP has copied the same objective and bounds and set the same flags and counters.
The result is the RAW outcome; the decision (what the outcome means for SCIP) is ``relaxation_protocol.interpret``.

Encoding (``pack`` / ``unpack``).  A container: 8-byte magic, u64 header length, UTF-8 JSON header ({"meta": ..., "arrays": [[name, dtype, shape,
offset, nbytes], ...]}, keys sorted), zero padding to a multiple of 8, then the arrays as raw little-endian bytes, each starting on a multiple of
8.  Floats in the JSON header round-trip exactly (repr); NaN and +-Infinity are written as such.

Request meta:  v, nvars, nlp, blocks [{size}], epsilon, feastol, enforceslater, clocktype, maxcoef.  The solver tolerance and the gap tolerance are
``feastol``; the penalty parameters and the start setting are those of relax_sdp.c.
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

import numpy as np

MAGIC = b"SEASDPI1"
VERSION = 1

SCIP_OKAY = 1
# the SCIP_SDPParam (type_sdpi.h) values this module sets
PAR = dict(EPSILON=0, GAPTOL=1, FEASTOL=2, SDPSOLVERFEASTOL=3, NPENALTYINCR=9, PENINFEASADJUST=13)
SETTING_UNSOLVED = -1                     # SCIP_SDPSOLVERSETTING_UNSOLVED

LIB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "seasdpi", "libseasdpi.so")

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
        table.append([name, dt, a.shape, off, len(raw)])
        pad = (-len(raw)) % 8
        blobs.append(raw + b"\0" * pad)
        off += len(raw) + pad
    head = json.dumps({"meta": meta, "arrays": table}, sort_keys=True, separators=(",", ":")).encode()
    hpad = (-(len(MAGIC) + 8 + len(head))) % 8
    return MAGIC + struct.pack("<Q", len(head)) + head + b"\0" * hpad + b"".join(blobs)


def unpack(buf: bytes):
    """(meta, {name: ndarray}) of a container; the arrays are private writable copies."""
    if not isinstance(buf, (bytes, bytearray, memoryview)) or bytes(buf[:len(MAGIC)]) != MAGIC:
        raise ValueError("not a SEASDPI container")
    (hl,) = struct.unpack("<Q", bytes(buf[len(MAGIC):len(MAGIC) + 8]))
    start = len(MAGIC) + 8
    head = json.loads(bytes(buf[start:start + hl]).decode())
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

    def __init__(self, size, var, nnz, row, col, val, crow, ccol, cval, frow, fcol, fval):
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


_BLOCK_FIELDS = ("var", "nnz", "row", "col", "val", "crow", "ccol", "cval", "frow", "fcol", "fval")


class Request:
    def __init__(self, meta, arrays):
        self.meta, self.arrays = meta, arrays
        self.nvars = int(meta["nvars"])
        self.nlp = int(meta["nlp"])
        self.blocks = [Block(b["size"], *[arrays["b%d.%s" % (i, k)] for k in _BLOCK_FIELDS])
                       for i, b in enumerate(meta["blocks"])]


def encode_request(*, obj, lb, ub, isint, blocks, lp, enforceslater, clocktype, epsilon, feastol, maxcoef) -> bytes:
    """Request bytes.  ``lp`` = dict(lhs, rhs, beg, ind, val) in sdpi's row convention (one row per SCIP row, beg has one entry per row)."""
    obj = np.asarray(obj, dtype=np.float64)
    n = obj.size
    arrays = {"obj": obj, "lb": np.asarray(lb, dtype=np.float64), "ub": np.asarray(ub, dtype=np.float64),
              "isint": np.asarray(isint, dtype=np.uint32),
              "lp_lhs": np.asarray(lp["lhs"], dtype=np.float64), "lp_rhs": np.asarray(lp["rhs"], dtype=np.float64),
              "lp_beg": np.asarray(lp["beg"], dtype=np.int32), "lp_ind": np.asarray(lp["ind"], dtype=np.int32),
              "lp_val": np.asarray(lp["val"], dtype=np.float64)}
    if not (arrays["lb"].size == arrays["ub"].size == arrays["isint"].size == n):
        raise ValueError("obj / lb / ub / isint must have the same length")
    for i, b in enumerate(blocks):
        for k in _BLOCK_FIELDS:
            arrays["b%d.%s" % (i, k)] = getattr(b, k)
    meta = dict(v=VERSION, nvars=n, nlp=arrays["lp_lhs"].size, blocks=[dict(size=b.size) for b in blocks],
                epsilon=float(epsilon), feastol=float(feastol), enforceslater=bool(enforceslater), clocktype=int(clocktype), maxcoef=float(maxcoef))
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
    f.argtypes = argtypes
    return f


class _Lib:
    def __init__(self, path):
        lib = C.CDLL(path)
        self.create = _sig(lib, "seasdpi_create", _I, C.POINTER(_P), _I)
        self.sdpi_of = _sig(lib, "seasdpi_sdpi", _P, _P)
        self.free = _sig(lib, "seasdpi_free", C.c_longlong, C.POINTER(_P))
        self.merge_const = _sig(lib, "seasdpi_merge_const", _I, _P, _D, _I, _P, _P, _P, _D, _P, _P, _P, C.POINTER(_I), _I)
        self.LoadSDP = _sig(lib, "SCIPsdpiLoadSDP", _I, _P, _I, _P, _P, _P, _P, _I, _P, _P, _I, _P, _P, _P, _P, _I, _P, _P, _P, _P, _P,
                            _I, _P, _P, _I, _P, _P, _P, _B)
        self.AddLPRows = _sig(lib, "SCIPsdpiAddLPRows", _I, _P, _I, _P, _P, _I, _P, _P, _P)
        self.Solve = _sig(lib, "SCIPsdpiSolve", _I, _P, _P, _P, _P, _P, _P, _P, _P, _P, _P, _I, _B, _D)
        self.SetRealpar = _sig(lib, "SCIPsdpiSetRealpar", _I, _P, _I, _D)
        self.SetIntpar = _sig(lib, "SCIPsdpiSetIntpar", _I, _P, _I, _I)
        self.ComputePenaltyparam = _sig(lib, "SCIPsdpiComputePenaltyparam", _I, _P, _D, C.POINTER(_D))
        self.ComputeMaxPenaltyparam = _sig(lib, "SCIPsdpiComputeMaxPenaltyparam", _I, _P, _D, C.POINTER(_D))
        self.DefaultNpenaltyIncr = _sig(lib, "SCIPsdpiGetDefaultSdpiSolverNpenaltyIncreases", _I)
        self.ClockSetType = _sig(lib, "SCIPsdpiClockSetType", None, _P, _I)
        for n in ("IsPrimalFeasible", "IsDualUnbounded", "IsDualInfeasible", "IsDualFeasible", "IsTimelimExc", "IsAcceptable"):
            setattr(self, n, _sig(lib, "SCIPsdpi" + n, _B, _P))
        self.GetLowerObjbound = _sig(lib, "SCIPsdpiGetLowerObjbound", _I, _P, C.POINTER(_D))
        self.GetDualSol = _sig(lib, "SCIPsdpiGetDualSol", _I, _P, C.POINTER(_D), _P)


_LIB = None


def _openblas_threads():
    """Sets the thread count of the OpenBLAS mapping the library resolved to to 1; does nothing if it cannot be queried."""
    try:
        ob = C.CDLL("libopenblas.so.0")           # already mapped by the library's dependency: dlopen returns the same mapping
        if ob.openblas_get_num_threads() != 1:
            ob.openblas_set_num_threads.argtypes = [C.c_int]
            ob.openblas_set_num_threads(1)
    except (OSError, AttributeError):
        pass


def load_library() -> _Lib:
    """Loads libseasdpi.so once per process.  OPENBLAS_NUM_THREADS is FORCED to 1 before the first load (OpenBLAS reads it when its shared
    object is mapped; SDPSOLVERPAR NTHREADS is not applied by this build); afterwards the thread count is read back and, if some earlier load
    left it above 1, set to 1."""
    global _LIB
    if _LIB is None:
        os.environ["OPENBLAS_NUM_THREADS"] = "1"
        os.environ.setdefault("OMP_NUM_THREADS", "1")
        lib = _Lib(LIB_PATH)
        _openblas_threads()
        _LIB = lib
    return _LIB


# ------------------------------------------------------------------------------------------------------------------------------ one solve

class SdpiError(RuntimeError):
    def __init__(self, stage, rc):
        super().__init__("%s returned %d" % (stage, rc))


def _ptr(a):
    return a.ctypes.data_as(_P) if a.size else None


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
    _ok("MergeArrays", rc)
    n = tlen.value
    return trow[:n], tcol[:n], tval[:n]


def _ok(stage, rc):
    """SCIP_CALL: anything but SCIP_OKAY aborts the solve with an SdpiError"""
    if rc != SCIP_OKAY:
        raise SdpiError(stage, rc)


def _load_sdp(L, h, req, consts):
    nb = len(req.blocks)
    keep = []                                       # the owners of the memory the pointers point to: alive during the call, which copies everything
    sizes = np.array([b.size for b in req.blocks], dtype=np.int32)
    nbv = np.array([b.var.size for b in req.blocks], dtype=np.int32)
    cnn = np.array([c[0].size for c in consts], dtype=np.int32)
    sdpnnonz = sum(int(b.nnz.sum()) for b in req.blocks)
    n_ = max(nb, 1)
    crow, ccol, cval, nvn, svar, srow, scol, sval = [(_P * n_)() for _ in range(8)]
    for i, blk in enumerate(req.blocks):
        crw, ccl, cvl = consts[i]
        if crw.size:
            crow[i], ccol[i], cval[i] = crw.ctypes.data, ccl.ctypes.data, cvl.ctypes.data
        nk = blk.var.size
        offs = np.concatenate([[0], np.cumsum(blk.nnz, dtype=np.int64)])
        nvn[i] = blk.nnz.ctypes.data if nk else None
        svar[i] = blk.var.ctypes.data if nk else None
        rr, cc, vv = (_P * max(nk, 1))(), (_P * max(nk, 1))(), (_P * max(nk, 1))()
        for k in range(nk):
            rr[k], cc[k], vv[k] = _seg(blk.row, offs, k, 4), _seg(blk.col, offs, k, 4), _seg(blk.val, offs, k, 8)
        keep += [rr, cc, vv]
        srow[i], scol[i], sval[i] = C.cast(rr, _P).value, C.cast(cc, _P).value, C.cast(vv, _P).value
    a = req.arrays
    isint = a["isint"]
    # relax_sdp.c:709: SCIPsdpiLoadSDP(sdpi, nvars, obj, lb, ub, isintegral, nsdpblocks, sizes, nblockvars, sdpconstnnonz, nconstblocknonz,
    #   constrow, constcol, constval, sdpnnonz, nblockvarnonz, sdpvar, row, col, val, 0, NULL, NULL, 0, NULL, NULL, NULL, conflictinfeas)
    rc = L.LoadSDP(h, req.nvars, _ptr(a["obj"]), _ptr(a["lb"]), _ptr(a["ub"]), _ptr(isint), nb, _ptr(sizes), _ptr(nbv), int(cnn.sum()), _ptr(cnn),
                   C.cast(crow, _P), C.cast(ccol, _P), C.cast(cval, _P), sdpnnonz, C.cast(nvn, _P), C.cast(svar, _P), C.cast(srow, _P),
                   C.cast(scol, _P), C.cast(sval, _P), 0, None, None, 0, None, None, None, 1)               # allfixedprimalray: TRUE
    _ok("LoadSDP", rc)


def _set_parameters(L, h, req):
    """relax_sdp.c:4665-5043 in this order, as far as they change anything in this build (see the module docstring)."""
    m = req.meta

    def real(name, v):
        _ok(name, L.SetRealpar(h, PAR[name], v))

    real("GAPTOL", m["feastol"])
    real("SDPSOLVERFEASTOL", m["feastol"])
    real("EPSILON", m["epsilon"])
    real("FEASTOL", m["feastol"])
    pen = _D()                                    # the two penalty parameters are computed INTO the interface (``sdpi->penaltyparam``); the values here are not read again
    _ok("ComputePenaltyparam", L.ComputePenaltyparam(h, float(m["maxcoef"]), C.byref(pen)))      # relaxing/SDP/penaltyparam = -1 -> computed
    maxpen = _D()
    _ok("ComputeMaxPenaltyparam", L.ComputeMaxPenaltyparam(h, pen.value, C.byref(maxpen)))        # relaxing/SDP/maxpenaltyparam = -1 -> computed
    _ok("NPENALTYINCR", L.SetIntpar(h, PAR["NPENALTYINCR"], L.DefaultNpenaltyIncr()))
    real("PENINFEASADJUST", 1.1)                   # SCIP-SDP's default (relax_sdp.c:60-110); SCIPsdpiCreate leaves the field unset


def run(req: Request, time_limit_s: float):
    """Drives the library for one request; returns (raw dict, y ndarray or None).

    raw keys:  error (a call returned a SCIP retcode other than SCIP_OKAY); acceptable; flags {name: bool} (only those calcRelax reads on the taken
    branch, see below); objforscip, objlb (only on the branch that reads them).  Branches (relax_sdp.c:4214-4370):  acceptable ->
    IsDualInfeasible, IsDualUnbounded, IsPrimalFeasible, IsDualFeasible, then GetDualSol (iff primal and dual feasible and neither infeasible nor
    unbounded);  not acceptable -> IsTimelimExc, GetLowerObjbound.  (IsObjlimExc is not read: DSDP has no objective limit, the getter says FALSE.)"""
    raw = dict(error=False)
    L = load_library()
    hh = _P()
    y_out = None
    _ok("seasdpi_create", L.create(C.byref(hh), 1))
    h = L.sdpi_of(hh)
    try:
        try:
            consts = [_merge_constants(L, hh, req, b) for b in req.blocks]
            _load_sdp(L, h, req, consts)
            _set_parameters(L, h, req)
            a = req.arrays
            _ok("AddLPRows", L.AddLPRows(h, req.nlp, _ptr(a["lp_lhs"]), _ptr(a["lp_rhs"]), a["lp_ind"].size, _ptr(a["lp_beg"]),
                                         _ptr(a["lp_ind"]), _ptr(a["lp_val"])))
            L.ClockSetType(h, int(req.meta["clocktype"]))
            rc = L.Solve(h, None, None, None, None, None, None, None, None, None, SETTING_UNSOLVED,
                         bool(req.meta["enforceslater"]), float(min(time_limit_s, 1e20)))
            _ok("Solve", rc)

            def flag(name):
                return bool(getattr(L, name)(h))

            raw["acceptable"] = flag("IsAcceptable")
            flags = {}
            raw["flags"] = flags
            if raw["acceptable"]:
                # solved (or decided in preprocessing): the CHECK_IF_SOLVED getters are valid from here on
                flags["IsDualInfeasible"] = flag("IsDualInfeasible")          # relax_sdp.c:4268
                flags["IsDualUnbounded"] = flag("IsDualUnbounded")            # 4288
                flags["IsPrimalFeasible"] = flag("IsPrimalFeasible")          # 4297
                flags["IsDualFeasible"] = flag("IsDualFeasible")
                if not flags["IsDualInfeasible"] and not flags["IsDualUnbounded"] and flags["IsPrimalFeasible"] and flags["IsDualFeasible"]:
                    y = np.zeros(req.nvars, dtype=np.float64)
                    obj = _D()
                    _ok("GetDualSol", L.GetDualSol(h, C.byref(obj), _ptr(y)))
                    raw["objforscip"] = obj.value
                    y_out = y
            else:
                flags["IsTimelimExc"] = flag("IsTimelimExc")
                if not flags["IsTimelimExc"]:
                    lbv = _D()
                    _ok("GetLowerObjbound", L.GetLowerObjbound(h, C.byref(lbv)))
                    raw["objlb"] = lbv.value
        except SdpiError:
            raw["error"] = True
    finally:
        L.free(C.byref(hh))
    return raw, y_out


def solve(payload: bytes, time_limit_s: float) -> bytes:
    """Worker entry: request bytes in, response bytes out (see the module docstring).  A fresh interface per request."""
    req = decode_request(payload)
    raw, y = run(req, time_limit_s)
    return encode_response(raw, y)


def encode_response(raw: dict, y) -> bytes:
    return pack(dict(v=VERSION, raw=raw), {} if y is None else {"y": y})
