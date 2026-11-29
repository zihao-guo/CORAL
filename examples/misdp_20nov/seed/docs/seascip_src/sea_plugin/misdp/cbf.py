"""CBF (Conic Benchmark Format, v1-3, uncompressed) reader for MISDP instances.

Duplicate coordinates (CBF v3, section 3.3) and duplicate SECTIONS are an error.  Out-of-range or non-integral indices, non-finite values and
unsupported cones raise ``CBFError``.  Supported: VAR with cones L+, L-, L=, F; INT; CON with the same cones; PSDCON; OBJSENSE;
OBJACOORD, OBJBCOORD, ACOORD, BCOORD, HCOORD, DCOORD.  PSDVAR, any other cone and OBJFCOORD/FCOORD are rejected with ``CBFError``.

Internal convention (always minimisation): for MAX sense ``c`` and ``d`` are negated at
load and ``sense`` keeps the original sense, so ``z_orig = -z_min`` when ``sense == 'MAX'``.

Data layout.  PSDCON block k is ``S(y) = A_0 + sum_i y_i A_i`` (CBF: D, H_i).  The file stores
the lower triangle only; it is mirrored here (never doubled).  ``PSDBlock.H`` is a CSC matrix of
shape (n*n, nvars) whose column i is ``vec(A_i)`` (full symmetric, row-major flatten), so that
``assemble(y)`` is one sparse matvec.
"""
from __future__ import annotations

import hashlib
import io
import math
import os
import re
from dataclasses import dataclass
from typing import Any, Dict, Iterator, List, Optional, Sequence, Tuple

import numpy as np
import scipy.sparse as sp

from sea_plugin.misdp.primal_certificate import int_mask
from sea_plugin.problem_types import read_raw


class CBFError(ValueError):
    """Unsupported or malformed CBF input."""


@dataclass(eq=False)          # compared and hashed by identity: ``psd_checks.py`` keys its cache by a weak reference to the block
class PSDBlock:
    """One PSD constraint ``A0 + sum_i y_i A_i >= 0`` (dense A0, sparse stacked A_i)."""

    dim: int
    A0: np.ndarray            # (n, n) dense symmetric float64
    H: sp.csc_matrix          # (n*n, nvars); column i = vec(A_i), full symmetric

    def assemble(self, y: np.ndarray) -> np.ndarray:
        """Dense ``A0 + sum_i y_i A_i`` (symmetric up to rounding)."""
        return assemble_block(self.A0, self.H, self.dim, y)

    @property
    def row_pattern(self) -> np.ndarray:
        """Whether some A_i has a nonzero entry at each (a,b) position, shape (n, n) bool."""
        return (np.diff(self.H.tocsr().indptr) > 0).reshape(self.dim, self.dim)

    def col_nnz(self) -> np.ndarray:
        """Number of nonzero entries of each A_i (its support is where this is positive)."""
        return np.diff(self.H.indptr)


def assemble_block(A0: np.ndarray, H: sp.csc_matrix, dim: int, y) -> np.ndarray:
    """Dense ``A0 + sum_i y_i A_i`` (symmetric up to rounding): ``PSDBlock.assemble`` and the runtime block of ``model.py`` both."""
    return A0 + (H @ np.asarray(y, dtype=np.float64)).reshape(dim, dim)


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
    sha256: Optional[str] = None   # the sha256 of the BYTES this instance was parsed from (``parse_cbf`` / ``parse_cbf_bytes`` set it); None for one made by hand

    @property
    def n(self) -> int:
        return self.c.size

    @property
    def is_int(self) -> np.ndarray:
        return int_mask(self.n, self.int_idx)

    def summary(self) -> Dict[str, Any]:
        """The counts of the variables and rows that ``s01_frontend.research_inputs.instance_stats`` copies."""
        return {
            "n": self.n, "n_int": self.int_idx.size, "rows": self.B.shape[0], "nnz_rows": self.B.nnz,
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
        arr = np.fromstring(" ".join(self.take_text(count)), sep=" ")
        if arr.size != count * ncols:
            raise CBFError(f"expected {count}x{ncols} numbers, got {arr.size}")
        return arr.reshape(count, ncols)

    def take_ints(self, count: int, what: str) -> List[int]:
        """``count`` (>= 0: ``_count`` read it) lines, each exactly one integer token (no truncation of 0.5, no nan)."""
        return [_toint(self.need(), what) for _ in range(count)]

    def take_text(self, count: int) -> List[str]:
        return [self.need() for _ in range(count)]


_INT_RE = re.compile(r"^[+-]?[0-9]+$")


def _toint(tok: str, what: str) -> int:
    if not _INT_RE.match(tok):
        raise CBFError(f"{what}: expected an integer, got {tok!r}")
    return int(tok)


def _count(rd: "_Reader", what: str) -> int:
    n = _toint(rd.need(), what)
    if n < 0:
        raise CBFError(f"{what}: negative count")
    return n


def _cones(rd: _Reader, kind: str) -> Tuple[int, List[Tuple[str, int]]]:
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
        if name not in ("L+", "L-", "L=", "F"):
            raise CBFError(f"unsupported cone {name!r} in {kind}")
        out.append((name, dim))
    if sum(d for _, d in out) != n:
        raise CBFError(f"{kind} cone dims do not sum to {n}")
    return n, out


def _sides(cones: List[Tuple[str, int]], bound: np.ndarray) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """``(lo, hi, keep)`` of the entries of ``bound`` under the cones: ``L+`` gives a lower side (the entry of ``bound``), ``L-`` an upper side, ``L=`` both,
    ``F`` none (and ``keep`` False: a free row is not a row).  A variable's sides are the zeros, a row's the negated constants."""
    lo, hi, keep = np.full(bound.size, -math.inf), np.full(bound.size, math.inf), np.ones(bound.size, dtype=bool)
    pos = 0
    for cname, dim in cones:
        sl = slice(pos, pos + dim)
        if cname == "L+":
            lo[sl] = bound[sl]
        elif cname == "L-":
            hi[sl] = bound[sl]
        elif cname == "L=":
            lo[sl] = hi[sl] = bound[sl]
        else:
            keep[sl] = False
        pos += dim
    return lo, hi, keep


def _check(arr: np.ndarray, what: str, idx_cols: Sequence[Tuple[int, int]]) -> None:
    """Reject non-finite values and indices outside [0, bound) or non-integral. ``idx_cols`` = (col, bound)."""
    if not np.all(np.isfinite(arr)):
        raise CBFError(f"{what}: non-finite value")
    for col, bound in idx_cols:
        x = arr[:, col]
        if np.any(x != np.round(x)) or np.any(x < 0) or np.any(x >= bound):
            raise CBFError(f"{what}: index out of range (column {col}, bound {bound})")


def parse_cbf_bytes(raw: bytes, name: str) -> MISDPInstance:
    """Parse CBF text given as bytes (what ``read_raw`` returned); the instance carries ``sha256`` = the hash of THESE bytes: the identity of an instance is the hash of the
    bytes that were parsed, never of a file that was read at another time."""
    text = io.TextIOWrapper(io.BytesIO(raw), encoding="utf-8")      # as ``open(path, "r")``: universal newlines
    try:
        with np.errstate(all="ignore"):
            inst = _parse(text, name)
    except CBFError:
        raise
    except (ValueError, IndexError, OverflowError, MemoryError, KeyError) as e:
        raise CBFError(f"malformed CBF: {type(e).__name__}: {e}") from e
    inst.sha256 = hashlib.sha256(raw).hexdigest()
    return inst


def instance_name(path: str) -> str:
    """The name of an instance after its file: the base name without its extension (``parse_cbf`` and the descriptor's ``parse_bytes`` both)."""
    return os.path.splitext(os.path.basename(path))[0]


def parse_cbf(path: str, name: Optional[str] = None) -> MISDPInstance:
    """Parse an uncompressed CBF file with PSDCON only. Raises ``CBFError`` for any malformed input.  THE loading function: the file is opened once, its bytes are hashed and the
    same bytes are parsed (``.sha256`` of the result is the hash of what was parsed)."""
    if name is None:
        name = instance_name(path)
    return parse_cbf_bytes(read_raw(path), name)


def _parse(f: Any, name: str) -> MISDPInstance:
    sense = "MIN"
    nvar = 0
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
    rd = _Reader(f)
    while True:
        sec = rd.line()
        if sec is None:
            break
        if sec in seen:
            raise CBFError(f"duplicate section {sec}")
        seen.add(sec)
        if sec == "VER":
            v = _toint(rd.need(), sec)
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
            nvar, var_cones = _cones(rd, sec)
        elif sec == "INT":
            ints = rd.take_ints(_count(rd, sec), sec)
        elif sec == "CON":
            ncon, con_cones = _cones(rd, sec)
        elif sec == "PSDCON":
            psd_dims = rd.take_ints(_count(rd, sec), sec)
        elif sec == "OBJACOORD":
            objA = rd.take(_count(rd, sec), 2)
        elif sec == "OBJBCOORD":
            objb = float(rd.need())  # ValueError -> CBFError
        elif sec == "ACOORD":
            A = rd.take(_count(rd, sec), 3)
        elif sec == "BCOORD":
            bco = rd.take(_count(rd, sec), 2)
        elif sec == "HCOORD":
            H = rd.take(_count(rd, sec), 5)
        elif sec == "DCOORD":
            D = rd.take(_count(rd, sec), 4)
        else:
            raise CBFError(f"unknown section {sec!r}")
    if nvar == 0:
        raise CBFError("no VAR section")
    if not psd_dims:
        raise CBFError("no PSDCON section")
    if any(dd <= 0 for dd in psd_dims):
        raise CBFError("non-positive PSD dimension")
    npsd = len(psd_dims)
    maxdim = max(psd_dims)
    if not math.isfinite(objb):
        raise CBFError("OBJBCOORD: non-finite value")
    ints_a = np.array(sorted(set(ints)), dtype=np.int64)
    if ints_a.size and (ints_a.min() < 0 or ints_a.max() >= nvar):
        raise CBFError("INT: index out of range")
    _check(objA, "OBJACOORD", [(0, nvar)])
    _check(A, "ACOORD", [(0, ncon), (1, nvar)])
    _check(bco, "BCOORD", [(0, ncon)])
    _check(H, "HCOORD", [(0, npsd), (1, nvar), (2, maxdim), (3, maxdim)])
    _check(D, "DCOORD", [(0, npsd), (1, maxdim), (2, maxdim)])
    dims_a = np.array(psd_dims)
    for arr, cols, nm in ((H, (2, 3), "HCOORD"), (D, (1, 2), "DCOORD")):
        dk = dims_a[arr[:, 0].astype(np.int64)]
        if np.any(arr[:, cols[0]] >= dk) or np.any(arr[:, cols[1]] >= dk):
            raise CBFError(f"{nm}: entry outside its block")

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

    l, u, _ = _sides(var_cones, np.zeros(nvar))

    c = np.zeros(nvar)
    np.add.at(c, objA[:, 0].astype(np.int64), objA[:, 1])
    if sense == "MAX":
        c = -c
        objb = -objb

    # linear rows: a^T y + b in K
    rows_b = np.zeros(ncon)
    np.add.at(rows_b, bco[:, 0].astype(np.int64), bco[:, 1])
    B = sp.csr_matrix((A[:, 2], (A[:, 0].astype(np.int64), A[:, 1].astype(np.int64))), shape=(ncon, nvar))
    lo, hi, keep = _sides(con_cones, -rows_b)
    if not keep.all():
        B, lo, hi = B[np.flatnonzero(keep)], lo[keep], hi[keep]

    blocks: List[PSDBlock] = []
    for k, n in enumerate(psd_dims):
        A0 = np.zeros((n, n))
        Dk = D[D[:, 0] == k]
        if Dk.shape[0]:
            a, b, v = Dk[:, 1].astype(np.int64), Dk[:, 2].astype(np.int64), Dk[:, 3]
            if np.any(a < b):
                raise CBFError("DCOORD entry above the diagonal (lower triangle expected)")
            np.add.at(A0, (a, b), v)
            off = a != b
            np.add.at(A0, (b[off], a[off]), v[off])
        Hk = H[H[:, 0] == k]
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
        blocks.append(PSDBlock(n, A0, Hm))
    return MISDPInstance(name, sense, c, objb, l, u, ints_a,
                         B, lo, hi, blocks)
