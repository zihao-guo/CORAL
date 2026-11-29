"""Shared clock (DESIGN §5.1): e = seconds since the sandbox launched the process, on CLOCK_MONOTONIC.

`SEASCIP_T0` carries the parent's `time.monotonic()` value read immediately before `Popen`. Without it (manual
runs) the origin is this module's import time, or ``init(t0_epoch)`` (wall-clock `time.time()` of the launch).
"""
from __future__ import annotations

import os
import time

_IMPORT = time.monotonic()
ORIGIN = _IMPORT
SOURCE = "import"


def init(t0_epoch: float | None = None) -> str:
    """Set ORIGIN from SEASCIP_T0, else from t0_epoch, else keep the import time. Returns the source used."""
    global ORIGIN, SOURCE
    env = os.environ.get("SEASCIP_T0")
    if env:
        try:
            ORIGIN, SOURCE = float(env), "SEASCIP_T0"
            return SOURCE
        except ValueError:
            pass
    if t0_epoch is not None:
        ORIGIN, SOURCE = time.monotonic() - max(0.0, time.time() - t0_epoch), "t0_epoch"
    return SOURCE


def elapsed() -> float:
    return time.monotonic() - ORIGIN
