"""Bounds trajectory: SCIP events -> ``bounds.jsonl`` (time to first incumbent / optimality in the evaluation reports).

``BESTSOLFOUND``  -> ``{"kind":"primal","t":t,"z":objective of the best solution}`` (minimisation space, whatever the model's sense)
``NODESOLVED``    -> ``{"kind":"global","t":t,"L":getDualbound(),"nodes":n}`` whenever the global dual bound changed (same space)
Non-finite bounds are never written.  ``t`` is the run clock (seconds since the launch).
"""
from __future__ import annotations

import json
import math
from typing import Callable, Optional

from pyscipopt import Eventhdlr, SCIP_EVENTTYPE, SCIP_STAGE

_BIG = 1e19             # an infinity guard, not an acceptance tolerance


def _default_clock() -> float:
    from s02_solver.run import clock
    return clock.elapsed()


class BoundsEventhdlr(Eventhdlr):
    def __init__(self, path: str, clock: Optional[Callable[[], float]] = None):
        super().__init__()
        self.path = path
        self.clock = clock or _default_clock
        self._f = open(path, "w", buffering=1)
        self._last_L: Optional[float] = None
        self._last_z: Optional[float] = None
        self.n_written = 0

    # ---- SCIP callbacks
    def eventinit(self):
        self.model.catchEvent(SCIP_EVENTTYPE.BESTSOLFOUND, self)
        self.model.catchEvent(SCIP_EVENTTYPE.NODESOLVED, self)

    def eventexit(self):
        for t in (SCIP_EVENTTYPE.BESTSOLFOUND, SCIP_EVENTTYPE.NODESOLVED):
            try:
                self.model.dropEvent(t, self)
            except Exception:                                     # noqa: BLE001
                pass

    def eventexec(self, event):
        try:
            typ = event.getType()
            if typ & SCIP_EVENTTYPE.BESTSOLFOUND:
                self._primal()
            if typ & SCIP_EVENTTYPE.NODESOLVED:
                self._global()
        except Exception:                                         # noqa: BLE001 - diagnostics must never break a solve
            pass

    # ---- records
    def _min_space(self, v: float) -> float:
        return -v if self.model.getObjectiveSense() == "maximize" else v

    def _write(self, rec: dict) -> None:
        self._f.write(json.dumps(rec) + "\n")
        self.n_written += 1

    def _primal(self) -> None:
        sol = self.model.getBestSol()
        if sol is None:
            return
        z = self._min_space(float(self.model.getSolObjVal(sol)))
        if math.isfinite(z) and z != self._last_z:
            self._last_z = z
            self._write({"kind": "primal", "t": self.clock(), "z": z})

    def _global(self) -> None:
        L = self._min_space(float(self.model.getDualbound()))
        if math.isfinite(L) and abs(L) < _BIG and L != self._last_L:
            self._last_L = L
            self._write({"kind": "global", "t": self.clock(), "L": L, "nodes": int(self.model.getNNodes())})

    def _stage_ok(self) -> bool:
        """getDualbound / getBestSol are only safe while a transformed problem exists (a freed transform segfaults)."""
        try:
            return self.model.getStage() in (SCIP_STAGE.SOLVING, SCIP_STAGE.SOLVED)
        except Exception:                                         # noqa: BLE001
            return False

    def flush(self) -> None:
        """Record the current incumbent and global bound (post-solve) if they changed; a no-op outside SOLVING/SOLVED."""
        if not self._stage_ok():
            return
        try:
            self._primal()
            self._global()
        except Exception:                                         # noqa: BLE001
            pass

    def finalize(self, model=None) -> None:     # `model` is accepted for symmetry; the handler uses its own
        """flush(), then close the file."""
        self.flush()
        self.close()

    def close(self) -> None:
        try:
            self._f.close()
        except Exception:                                         # noqa: BLE001
            pass


def attach(model, path: str, clock: Optional[Callable[[], float]] = None) -> BoundsEventhdlr:
    """Create the handler, include it in ``model`` as ``sea_trajectory`` and return it."""
    h = BoundsEventhdlr(path, clock)
    model.includeEventhdlr(h, "sea_trajectory", "bounds trajectory (runtime-owned)")
    return h


def read_trajectory(path: str) -> list:
    out = []
    try:
        with open(path) as f:
            for line in f:
                line = line.strip()
                if line:
                    try:
                        out.append(json.loads(line))
                    except ValueError:
                        continue
    except OSError:
        pass
    return out
