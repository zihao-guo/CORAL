"""CBF (Conic Benchmark Format, v1-3, uncompressed) reader for MISDP instances.

Duplicate coordinates: CBF v3 (section 3.3) declares them invalid; summing them is a PROJECT compatibility
extension, enabled by ``allow_duplicates=True`` and refused (``CBFError``) when False.  Duplicate SECTIONS are
always an error.  Out-of-range or non-integral indices, non-finite values and
unsupported cones raise ``CBFError``.  Supported: VAR with cones L+, L-, L=, F; INT; CON with the same cones; PSDCON; OBJSENSE;
OBJACOORD, OBJBCOORD, ACOORD, BCOORD, HCOORD, DCOORD.  Cones Q/QR/EXP are accepted in VAR/CON only when
their IR kind (soc/rsoc/exp) is in ``kinds`` (see ir.py).  PSDVAR (and any other cone,
OBJFCOORD/FCOORD) is rejected with ``CBFError``.

Internal convention (always minimisation): for MAX sense ``c`` and ``d`` are negated at
load and ``sense`` keeps the original sense, so ``z_orig = -z_min`` when ``sense == 'MAX'``.

Data layout.  PSDCON block k is ``S(y) = A_0 + sum_i y_i A_i`` (CBF: D, H_i).  The file stores
the lower triangle only; it is mirrored here (never doubled).  ``PSDBlock.H`` is a CSC matrix of
shape (n*n, nvars) whose column i is ``vec(A_i)`` (full symmetric, row-major flatten), so that
``assemble(y)`` is one sparse matvec and ``<Z, A_i>`` for all i is one transposed matvec.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import Any, Dict, Iterator, List, Optional, Sequence, Tuple

import numpy as np
import scipy.sparse as sp

INF = math.inf


class CBFError(ValueError):
    """Unsupported or malformed CBF input."""


@dataclass
class PSDBlock:
    """One PSD constraint ``A0 + sum_i y_i A_i >= 0`` (dense A0, sparse stacked A_i)."""

    dim: int
    A0: np.ndarray            # (n, n) dense symmetric float64
    H: sp.csc_matrix          # (n*n, nvars); column i = vec(A_i), full symmetric
    _absH: Optional[sp.csc_matrix] = field(default=None, repr=False)
    _rown: Optional[np.ndarray] = field(default=None, repr=False)
    _coo: Optional[Tuple] = field(default=None, repr=False)

    @property
    def nvars(self) -> int:
        return self.H.shape[1]

    @property
    def absH(self) -> sp.csc_matrix:
        if self._absH is None:
            self._absH = abs(self.H).tocsc()
        return self._absH

    def A(self, i: int) -> sp.csr_matrix:
        """A_i as a sparse n x n matrix."""
        col = self.H[:, i].toarray().ravel()
        return sp.csr_matrix(col.reshape(self.dim, self.dim))

    def assemble(self, y: np.ndarray) -> np.ndarray:
        """Dense ``A0 + sum_i y_i A_i`` (symmetric up to rounding)."""
        return self.A0 + (self.H @ np.asarray(y, dtype=np.float64)).reshape(self.dim, self.dim)

    def inner(self, Z: np.ndarray) -> np.ndarray:
        """Vector of ``<Z, A_i>`` for all i."""
        return self.H.T @ np.asarray(Z, dtype=np.float64).ravel()

    def abs_inner(self, Z: np.ndarray) -> np.ndarray:
        """Vector of ``<|Z|, |A_i|>`` for all i."""
        return self.absH.T @ np.abs(np.asarray(Z, dtype=np.float64)).ravel()

    @property
    def row_nnz(self) -> np.ndarray:
        """Number of nonzero A_i entries at each (a,b) position, shape (n, n)."""
        if getattr(self, "_rown", None) is None:
            self._rown = np.diff(self.H.tocsr().indptr).reshape(self.dim, self.dim)
        return self._rown

    @property
    def coo(self) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
        """(vec-row ab, column i, value) of every stored nonzero of the stacked A_i."""
        if getattr(self, "_coo", None) is None:
            m = self.H.tocoo()
            self._coo = (m.row.astype(np.int64), m.col.astype(np.int64), m.data.astype(np.float64))
        return self._coo

    def col_nnz(self) -> np.ndarray:
        return np.diff(self.H.indptr)


@dataclass
class MISDPInstance:
    name: str
    sense: str                 # original sense: 'MIN' or 'MAX'
    c: np.ndarray              # (n,), already negated for MAX
    d: float                   # objective constant, already negated for MAX
    l: np.ndarray
    u: np.ndarray
    int_idx: np.ndarray        # sorted integer column indices
    B: sp.csr_matrix           # (m, n) linear rows  b_lo <= B y <= b_hi
    b_lo: np.ndarray
    b_hi: np.ndarray
    blocks: List[PSDBlock]
    # Formulation IR: constraint objects in id order (psd blocks first, id == block index, then
    # non-PSD cone/quadratic objects in file order).  Empty => synthesised from ``blocks``.  Trailing + defaulted so the
    # positional constructors keep working; ``blocks`` stays the PSD subset.
    objects: Tuple[Any, ...] = ()

    def __post_init__(self) -> None:
        if not self.objects:
            from s01_frontend.ingest.objects import ConeObject
            self.objects = tuple(
                ConeObject(k, "psd", k, blk, np.flatnonzero(np.diff(blk.H.indptr) > 0), f"PSDCON[{k}]", k)
                for k, blk in enumerate(self.blocks))

    @property
    def n(self) -> int:
        return int(self.c.size)

    @property
    def is_int(self) -> np.ndarray:
        m = np.zeros(self.n, dtype=bool)
        m[self.int_idx] = True
        return m

    def assemble(self, block: int, y: np.ndarray) -> np.ndarray:
        return self.blocks[block].assemble(y)

    def orig_obj(self, z_min: float) -> float:
        """Convert an internal (minimisation) value to the original sense."""
        return -z_min if self.sense == "MAX" else z_min

    def summary(self) -> Dict[str, Any]:
        return {
            "name": self.name, "sense": self.sense, "n": self.n, "n_int": int(self.int_idx.size),
            "rows": int(self.B.shape[0]), "nnz_rows": int(self.B.nnz),
            "block_dims": [b.dim for b in self.blocks],
            "nnz_psd": int(sum(b.H.nnz for b in self.blocks)),
            "n_inf_bound_cols": int(np.sum(np.isinf(self.l) | np.isinf(self.u))),
        }


# ----------------------------------------------------------------------------- parsing

class _Reader:
    def __init__(self, f):
        self.it: Iterator[str] = iter(f)

    def line(self) -> Optional[str]:
        for s in self.it:
            s = s.strip()
            if s and not s.startswith("#"):
                return s
        return None

    def need(self) -> str:
        s = self.line()
        if s is None:
            raise CBFError("unexpected end of file")
        return s

    def take(self, count: int, ncols: int) -> np.ndarray:
        """Read ``count`` non-blank lines of ``ncols`` numeric tokens -> (count, ncols) float64."""
        if count == 0:
            return np.zeros((0, ncols))
        buf = []
        while len(buf) < count:
            buf.append(self.need())
        arr = np.fromstring(" ".join(buf), sep=" ", dtype=np.float64)
        if arr.size != count * ncols:
            raise CBFError(f"expected {count}x{ncols} numbers, got {arr.size}")
        return arr.reshape(count, ncols)

    def take_ints(self, count: int, what: str) -> List[int]:
        """``count`` lines, each exactly one integer token (no truncation of 0.5, no nan)."""
        if count < 0:
            raise CBFError(f"{what}: negative count")
        return [_toint(self.need(), what) for _ in range(count)]

    def take_text(self, count: int) -> List[str]:
        return [self.need() for _ in range(count)]


_INT_RE = re.compile(r"^[+-]?[0-9]+$")


def _toint(tok: str, what: str) -> int:
    tok = tok.strip()
    if not _INT_RE.match(tok):
        raise CBFError(f"{what}: expected an integer, got {tok!r}")
    return int(tok)


def _count(rd: "_Reader", what: str) -> int:
    n = _toint(rd.need(), what)
    if n < 0:
        raise CBFError(f"{what}: negative count")
    return n


_SECTIONS = {"VER", "OBJSENSE", "PSDVAR", "VAR", "INT", "CON", "PSDCON", "OBJFCOORD", "OBJACOORD",
             "OBJBCOORD", "FCOORD", "ACOORD", "BCOORD", "HCOORD", "DCOORD"}


# CBF cone names accepted beyond L+/L-/L=/F, per IR kind.  The conventions follow the MOSEK CBF documentation PROSE
# (https://docs.mosek.com/latest/opt-server/cbf-format.html; the retrieved page is the current, v4-labelled edition,
# whose examples are the v3 ones):
#   Q   (p; x)      p >= ||x||_2                      -> 'soc'   (p first)
#   QR  (p; q; x)   2pq >= ||x||^2, p, q >= 0         -> 'rsoc'  (p, q first)
#   EXP (t, s, r)   t >= s*exp(r/s), s > 0; closure: s = 0, t >= 0, r <= 0   -> 'exp'
# The code enforces the minimum dimensions 2 / 3 / exactly 3 stated in the prose; the doc's table says 1 / 2 / 3.
# POW/DPOW need the POWCONES/POW*CONES sections and "@k:POW" cone names, which this parser does not read:
# TODO: add POWCONES parsing + 'pow' kind; until then POW/DPOW stay rejected with the original message.
_CBF_KIND_OF = {"Q": "soc", "QR": "rsoc", "EXP": "exp"}
_CBF_MIN_DIM = {"Q": 2, "QR": 3, "EXP": 3}


def _cones(rd: _Reader, kind: str, kinds: frozenset = frozenset()) -> Tuple[int, List[Tuple[str, int]]]:
    hdr = rd.need().split()
    if len(hdr) < 2:
        raise CBFError(f"{kind}: malformed header")
    n, k = _toint(hdr[0], kind), _toint(hdr[1], kind)
    if n < 0 or k < 0:
        raise CBFError(f"{kind}: negative count")
    out = []
    for line in rd.take_text(k):
        parts = line.split()
        if len(parts) != 2:
            raise CBFError(f"{kind}: malformed cone line {line!r}")
        name, dim = parts[0], _toint(parts[1], kind)
        if dim <= 0:
            raise CBFError(f"{kind}: non-positive cone dimension")
        if name not in ("L+", "L-", "L=", "F") and _CBF_KIND_OF.get(name) not in kinds:
            raise CBFError(f"unsupported cone {name!r} in {kind}")
        if name in _CBF_MIN_DIM and (dim < _CBF_MIN_DIM[name] or (name == "EXP" and dim != 3)):
            raise CBFError(f"{kind}: cone {name} has bad dimension {dim}")
        out.append((name, dim))
    if sum(d for _, d in out) != n:
        raise CBFError(f"{kind} cone dims do not sum to {n}")
    return n, out


def _check(arr: np.ndarray, what: str, idx_cols: Sequence[Tuple[int, int]]) -> np.ndarray:
    """Reject non-finite values and indices outside [0, bound) or non-integral. ``idx_cols`` = (col, bound)."""
    if arr.size and not np.all(np.isfinite(arr)):
        raise CBFError(f"{what}: non-finite value")
    for col, bound in idx_cols:
        x = arr[:, col]
        if np.any(x != np.round(x)) or np.any(x < 0) or np.any(x >= bound):
            raise CBFError(f"{what}: index out of range (column {col}, bound {bound})")
    return arr


def parse_cbf(path: str, name: Optional[str] = None, allow_duplicates: bool = False,
              kinds: frozenset = frozenset({"psd_block"})) -> MISDPInstance:
    """Parse an uncompressed CBF file with PSDCON only. Raises ``CBFError`` for any malformed input."""
    import os
    if name is None:
        name = os.path.splitext(os.path.basename(path))[0]
    with open(path, "r") as f:
        return parse_cbf_stream(f, name, allow_duplicates, kinds)


def parse_cbf_stream(f: Any, name: str = "stream", allow_duplicates: bool = False,
                     kinds: frozenset = frozenset({"psd_block"})) -> MISDPInstance:
    """Parse from any iterable of lines (e.g. ``io.StringIO``); see ``parse_cbf``."""
    try:
        with np.errstate(all="ignore"):
            return _parse(f, name, allow_duplicates, frozenset(kinds))
    except CBFError:
        raise
    except (ValueError, IndexError, OverflowError, MemoryError, KeyError) as e:
        raise CBFError(f"malformed CBF: {type(e).__name__}: {e}") from e


def _parse(f: Any, name: str, allow_duplicates: bool, kinds: frozenset = frozenset({"psd_block"})) -> MISDPInstance:
    sense = "MIN"
    nvar = 0
    var_cones: List[Tuple[str, int]] = []
    con_cones: List[Tuple[str, int]] = []
    ncon = 0
    ints: List[int] = []
    psd_dims: List[int] = []
    objA = np.zeros((0, 2))
    objb = 0.0
    A = np.zeros((0, 3))
    bco = np.zeros((0, 2))
    H = np.zeros((0, 5))
    D = np.zeros((0, 4))
    seen: set = set()
    if True:
        rd = _Reader(f)
        while True:
            sec = rd.line()
            if sec is None:
                break
            if sec not in _SECTIONS:
                raise CBFError(f"unknown section {sec!r}")
            if sec in seen:
                raise CBFError(f"duplicate section {sec}")
            seen.add(sec)
            if sec == "VER":
                v = _toint(rd.need(), "VER")
                if v not in (1, 2, 3):
                    raise CBFError(f"unsupported CBF version {v}")
            elif sec == "OBJSENSE":
                sense = rd.need().upper()
                if sense not in ("MIN", "MAX"):
                    raise CBFError(f"bad OBJSENSE {sense!r}")
            elif sec == "PSDVAR":
                raise CBFError("PSDVAR is not supported (PSDCON only)")
            elif sec in ("OBJFCOORD", "FCOORD"):
                raise CBFError(f"{sec} (PSDVAR data) is not supported")
            elif sec == "VAR":
                nvar, var_cones = _cones(rd, "VAR", kinds)
            elif sec == "INT":
                ints = rd.take_ints(_count(rd, "INT"), "INT")
            elif sec == "CON":
                ncon, con_cones = _cones(rd, "CON", kinds)
            elif sec == "PSDCON":
                psd_dims = rd.take_ints(_count(rd, "PSDCON"), "PSDCON")
            elif sec == "OBJACOORD":
                objA = rd.take(_count(rd, "OBJACOORD"), 2)
            elif sec == "OBJBCOORD":
                objb = float(rd.need())  # ValueError -> CBFError
            elif sec == "ACOORD":
                A = rd.take(_count(rd, "ACOORD"), 3)
            elif sec == "BCOORD":
                bco = rd.take(_count(rd, "BCOORD"), 2)
            elif sec == "HCOORD":
                H = rd.take(_count(rd, "HCOORD"), 5)
            elif sec == "DCOORD":
                D = rd.take(_count(rd, "DCOORD"), 4)
    if nvar == 0:
        raise CBFError("no VAR section")
    has_extra = any(nm in _CBF_KIND_OF for nm, _ in var_cones + con_cones)
    if not psd_dims and not has_extra:
        raise CBFError("no PSDCON section")
    if any(dd <= 0 for dd in psd_dims):
        raise CBFError("non-positive PSD dimension")
    npsd = len(psd_dims)
    maxdim = max(psd_dims) if psd_dims else 1
    if not math.isfinite(objb):
        raise CBFError("OBJBCOORD: non-finite value")
    ints_a = np.array(ints, dtype=np.int64)
    if ints_a.size and (ints_a.min() < 0 or ints_a.max() >= nvar):
        raise CBFError("INT: index out of range")
    _check(objA, "OBJACOORD", [(0, nvar)])
    _check(A, "ACOORD", [(0, max(ncon, 0)), (1, nvar)])
    _check(bco, "BCOORD", [(0, max(ncon, 0))])
    _check(H, "HCOORD", [(0, npsd), (1, nvar), (2, maxdim), (3, maxdim)])
    _check(D, "DCOORD", [(0, npsd), (1, maxdim), (2, maxdim)])
    dims_a = np.array(psd_dims)
    for arr, cols, nm in ((H, (2, 3), "HCOORD"), (D, (1, 2), "DCOORD")):
        if arr.shape[0]:
            dk = dims_a[arr[:, 0].astype(np.int64)]
            if np.any(arr[:, cols[0]] >= dk) or np.any(arr[:, cols[1]] >= dk):
                raise CBFError(f"{nm}: entry outside its block")

    if not allow_duplicates:
        for arr, cols, nm in ((objA, [0], "OBJACOORD"), (A, [0, 1], "ACOORD"), (bco, [0], "BCOORD"),
                              (H, [0, 1, 2, 3], "HCOORD"), (D, [0, 1, 2], "DCOORD")):
            if arr.shape[0] > 1:
                key = np.zeros(arr.shape[0], dtype=np.int64)
                for cc in cols:      # mixed-radix encoding of the coordinate tuple (all indices validated above)
                    key = key * (int(arr[:, cc].max()) + 1) + arr[:, cc].astype(np.int64)
                if np.unique(key).shape[0] != key.shape[0]:
                    raise CBFError(f"{nm}: duplicate coordinates (invalid in CBF v3 section 3.3)")
    if "VER" not in seen:
        raise CBFError("missing VER section")

    l = np.full(nvar, -INF)
    u = np.full(nvar, INF)
    pos = 0
    extra: List[Any] = []                      # (kind, AffineCone, source) of non-PSD cones, file order (VAR then CON)
    for cname, dim in var_cones:
        sl = slice(pos, pos + dim)
        if cname in _CBF_KIND_OF:
            from s01_frontend.ingest.ir import AffineCone
            F = sp.csr_matrix((np.ones(dim), (np.arange(dim), np.arange(pos, pos + dim))), shape=(dim, nvar))
            extra.append((_CBF_KIND_OF[cname], AffineCone(F, np.zeros(dim)), f"VAR[{pos}:{pos + dim}] {cname}"))
        if cname == "L+":
            l[sl] = 0.0
        elif cname == "L-":
            u[sl] = 0.0
        elif cname == "L=":
            l[sl] = 0.0
            u[sl] = 0.0
        pos += dim

    c = np.zeros(nvar)
    if objA.shape[0]:
        np.add.at(c, objA[:, 0].astype(np.int64), objA[:, 1])
    d = float(objb)
    if sense == "MAX":
        c = -c
        d = -d

    if not (np.all(np.isfinite(c)) and math.isfinite(d)):
        raise CBFError("objective overflow after accumulating duplicate coordinates")
    # linear rows: a^T y + b in K
    rows_b = np.zeros(ncon)
    if bco.shape[0]:
        np.add.at(rows_b, bco[:, 0].astype(np.int64), bco[:, 1])
    if not np.all(np.isfinite(rows_b)):
        raise CBFError("BCOORD overflow after accumulation")
    Bfull = sp.csr_matrix((A[:, 2], (A[:, 0].astype(np.int64), A[:, 1].astype(np.int64))),
                          shape=(ncon, nvar)) if A.shape[0] else sp.csr_matrix((ncon, nvar))
    if not np.all(np.isfinite(Bfull.data)):
        raise CBFError("ACOORD overflow after accumulation")
    lo = np.full(ncon, -INF)
    hi = np.full(ncon, INF)
    keep = np.ones(ncon, dtype=bool)
    pos = 0
    for cname, dim in con_cones:
        sl = slice(pos, pos + dim)
        b = rows_b[sl]
        if cname == "L+":
            lo[sl] = -b
        elif cname == "L-":
            hi[sl] = -b
        elif cname == "L=":
            lo[sl] = -b
            hi[sl] = -b
        else:
            keep[sl] = False
            if cname in _CBF_KIND_OF:
                from s01_frontend.ingest.ir import AffineCone
                extra.append((_CBF_KIND_OF[cname], AffineCone(Bfull[sl].tocsr(), rows_b[sl].copy()),
                              f"CON[{pos}:{pos + dim}] {cname}"))
        pos += dim
    B = Bfull[np.flatnonzero(keep)].tocsr() if not keep.all() else Bfull
    lo, hi = lo[keep], hi[keep]

    blocks: List[PSDBlock] = []
    for k, n in enumerate(psd_dims):
        A0 = np.zeros((n, n))
        Dk = D[D[:, 0] == k] if D.shape[0] else D
        if Dk.shape[0]:
            a, b, v = Dk[:, 1].astype(np.int64), Dk[:, 2].astype(np.int64), Dk[:, 3]
            if np.any(a < b):
                raise CBFError("DCOORD entry above the diagonal (lower triangle expected)")
            np.add.at(A0, (a, b), v)
            off = a != b
            np.add.at(A0, (b[off], a[off]), v[off])
        Hk = H[H[:, 0] == k] if H.shape[0] else H
        if Hk.shape[0]:
            j = Hk[:, 1].astype(np.int64)
            a, b, v = Hk[:, 2].astype(np.int64), Hk[:, 3].astype(np.int64), Hk[:, 4]
            if np.any(a < b):
                raise CBFError("HCOORD entry above the diagonal (lower triangle expected)")
            off = a != b
            r = np.concatenate([a * n + b, b[off] * n + a[off]])
            cc = np.concatenate([j, j[off]])
            vv = np.concatenate([v, v[off]])
            Hm = sp.csc_matrix((vv, (r, cc)), shape=(n * n, nvar))
        else:
            Hm = sp.csc_matrix((n * n, nvar))
        if not (np.all(np.isfinite(A0)) and np.all(np.isfinite(Hm.data))):
            raise CBFError(f"PSDCON {k}: overflow after accumulation")
        blocks.append(PSDBlock(n, A0, Hm))
    objects: Tuple[Any, ...] = ()
    if extra:
        from s01_frontend.ingest.objects import ConeObject
        objs = [ConeObject(k, "psd", k, blk, np.flatnonzero(np.diff(blk.H.indptr) > 0), f"PSDCON[{k}]", k)
                for k, blk in enumerate(blocks)]
        ordn: Dict[str, int] = {}
        for kd, ac, src in extra:
            o = ordn.get(kd, 0)
            ordn[kd] = o + 1
            objs.append(ConeObject(len(objs), kd, o, ac, np.unique(ac.F.indices).astype(np.int64), src, o))
        objects = tuple(objs)
    return MISDPInstance(name, sense, c, d, l, u, np.array(sorted(set(ints)), dtype=np.int64),
                         B, lo, hi, blocks, objects)
