"""Formulation IR.

A constraint object is an ``objects.ConeObject`` (one class, extended with ``cols``/``source``/``ordinal``); the
formulation is ``cbf.MISDPInstance`` (the class stays in cbf.py: it is imported from there by many modules, and instances are
never pickled; ``native_sdp`` serialises result envelopes only) with the trailing field ``objects``.  Kind names: the IR / support table call a PSD block ``psd_block``;
the registry key is ``psd``.  ``canon_kind`` maps registry/aliased names to IR names.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Tuple

import numpy as np
import scipy.sparse as sp

KINDS = ("psd_block", "soc", "rsoc", "exp", "pow", "quadratic", "bmi")
_CANON = {"psd": "psd_block"}


def canon_kind(kind: str) -> str:
    """IR kind name of a registry/legacy kind ('psd' -> 'psd_block')."""
    return _CANON.get(kind, kind)


@dataclass(frozen=True)
class AffineCone:
    """s(y) = F y + g in K (payload of soc / rsoc / exp / pow objects; ``params`` e.g. (alpha,) for pow)."""
    F: sp.csr_matrix
    g: np.ndarray
    params: Tuple[Any, ...] = ()


@dataclass(frozen=True)
class QuadraticData:
    """lo <= y' Q y + a' y <= hi."""
    Q: sp.csr_matrix
    a: np.ndarray
    lo: float
    hi: float
