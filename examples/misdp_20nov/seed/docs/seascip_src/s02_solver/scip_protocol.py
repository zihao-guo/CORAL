"""The protocol: the SCIP parameters every run pins, and their verification.

Pinned (``PINNED_PREFIXES`` / ``PINNED_EXACT``, and the parameters of the problem type's ``SETTINGS``): SCIP's defaults overlaid by
``settings(seed, extra)``.  Every other parameter is free (programs may set them).  The runtime sets only what the protocol needs:
  parallel/maxnthreads, lp/threads = 1, timing/clocktype = 2 (wall clock)   one core per run, one clock
  numerics/feastol = TOL                                                      the framework's one tolerance
  randomization/randomseedshift = seed                                        the evaluation seed
  limits/time                        T - reserve - setup time (set right before the solve)
  the problem type's ``SETTINGS``    what it needs beyond the above (the descriptor in ``sea_plugin``, with the reason)
Every parameter under ``constraints/sea_`` belongs to a constraint handler of the runtime.
"""
from __future__ import annotations

from sea_plugin import TOL          # the one tolerance: every check that accepts a solution or a solver's answer reads it or follows numerics/feastol

PINNED_PREFIXES = ("limits/", "parallel/", "timing/", "numerics/", "randomization/", "constraints/sea_")
PINNED_EXACT = ("lp/threads",)

GRACE = 5.0                         # s after T before the parent kills the run


def reportable(x: float) -> bool:
    """A bound or objective that SCIP reports as a value: ``abs(x) < 1e19`` (SCIP's infinity guard, no acceptance tolerance); an infinity and NaN are not."""
    return abs(x) < 1e19


def settings(seed: int, extra: dict) -> dict:
    """The generic protocol, then the problem type's ``SETTINGS`` (``extra``) last."""
    return {"parallel/maxnthreads": 1, "lp/threads": 1, "timing/clocktype": 2, "numerics/feastol": TOL,
            "randomization/randomseedshift": seed, **extra}


def pinned(name: str, extra: dict) -> bool:
    return name.startswith(PINNED_PREFIXES) or name in PINNED_EXACT or name in extra


def apply(model, seed: int, extra: dict) -> None:
    for k, v in settings(seed, extra).items():
        model.setParam(k, v)


def expected(model, extra: dict) -> dict:
    """The pinned parameters as the protocol wants them NOW (call right after ``apply`` and after setting limits/time)."""
    return {k: v for k, v in model.getParams().items() if pinned(k, extra)}


def differences(model, want: dict) -> dict:
    """{name: (wanted, found)} of every pinned parameter whose value differs from ``want``."""
    got = model.getParams()
    return {k: (v, got.get(k)) for k, v in want.items() if got.get(k) != v}
