"""The read-only instance a program receives (``register(model, inst, rt)``).

Minimisation space: ``c`` and ``d`` are negated for a MAX instance (``sense`` keeps the original sense), so the objective
SCIP minimises is ``c^T y + d``.  Block ``k`` is ``S_k(y) = A0 + sum_i y_i A_i >= 0``.  Every array is a read-only copy;
``y`` holds the original SCIP variables (index i is column i of every matrix).
"""
from __future__ import annotations

import numpy as np
import scipy.sparse as sp


def _ro(a) -> np.ndarray:
    a = np.array(a, copy=True)
    a.flags.writeable = False
    return a


class _Coefficients:
    """``block.A[i]`` = A_i as a sparse ``dim x dim`` matrix, built on first use."""

    def __init__(self, H: sp.csc_matrix, dim: int):
        self._H, self._dim, self._cache = H, dim, {}

    def __len__(self) -> int:
        return int(self._H.shape[1])

    def __getitem__(self, i) -> sp.csr_matrix:
        i = int(i)
        if i not in self._cache:
            self._cache[i] = sp.csr_matrix(self._H[:, i].toarray().reshape(self._dim, self._dim))
        return self._cache[i]


class Block:
    """One PSD block: ``dim``, ``A0`` (dense), ``H`` (CSC, column i = vec(A_i) row-major), ``A[i]``, ``support`` (the columns
    with a nonzero A_i) and ``assemble(y)``."""

    def __init__(self, blk):
        self.dim = int(blk.dim)
        self.A0 = _ro(blk.A0)
        self.H = sp.csc_matrix(blk.H, copy=True)
        self.A = _Coefficients(self.H, self.dim)
        self.support = _ro(np.flatnonzero(np.diff(self.H.indptr)))

    def assemble(self, y) -> np.ndarray:
        return self.A0 + (self.H @ np.asarray(y, dtype=np.float64)).reshape(self.dim, self.dim)


class Instance:
    """sense, n, c, d, l, u, int_idx, is_int, B, b_lo, b_hi (rows b_lo <= B y <= b_hi), blocks and y (the original
    SCIP variables).  The problem data only: nothing derived."""

    def __init__(self, parsed, y):
        self.sense = str(parsed.sense)
        self.n = int(parsed.n)
        self.c, self.d = _ro(parsed.c), float(parsed.d)
        self.l, self.u = _ro(parsed.l), _ro(parsed.u)
        self.int_idx, self.is_int = _ro(parsed.int_idx), _ro(parsed.is_int)
        self.B, self.b_lo, self.b_hi = sp.csr_matrix(parsed.B, copy=True), _ro(parsed.b_lo), _ro(parsed.b_hi)
        self.blocks = tuple(Block(b) for b in parsed.blocks)
        self.y = tuple(y)
