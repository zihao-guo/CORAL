"""The bounds trajectory: SCIP events -> ``bounds.jsonl`` (the time to the first incumbent and to optimality in the evaluation reports).

``BESTSOLFOUND``  -> ``{"kind":"primal","t":t,"z":objective of the best solution}`` (minimisation space, whatever the model's sense)
``NODESOLVED``    -> ``{"kind":"global","t":t,"L":getDualbound(),"nodes":n}`` whenever the global dual bound changed (same space)
Non-finite bounds are never written.  ``t`` is the run clock of ``solve.py`` (seconds since the parent launched the process); ``solve.run`` passes its
``elapsed`` in: this module cannot import the entry, which runs as ``__main__``.

The handler derives from a pyscipopt class, so importing this module loads pyscipopt: ``solve.run`` imports it, not ``solve`` itself.
"""
from __future__ import annotations

import json
import math
from typing import Callable, Optional

from pyscipopt import Eventhdlr, SCIP_EVENTTYPE, SCIP_STAGE

from s02_solver import scip_protocol


class BoundsEventhdlr(Eventhdlr):
    def __init__(self, path: str, clock: Callable[[], float]):
        super().__init__()
        self.clock = clock
        self._f = open(path, "w", buffering=1)
        self._last_L: Optional[float] = None
        self._last_z: Optional[float] = None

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

    def _primal(self) -> None:
        sol = self.model.getBestSol()
        if sol is None:
            return
        z = self._min_space(self.model.getSolObjVal(sol))
        if math.isfinite(z) and z != self._last_z:
            self._last_z = z
            self._write({"kind": "primal", "t": self.clock(), "z": z})

    def _global(self) -> None:
        L = self._min_space(self.model.getDualbound())
        if scip_protocol.reportable(L) and L != self._last_L:
            self._last_L = L
            self._write({"kind": "global", "t": self.clock(), "L": L, "nodes": self.model.getNNodes()})

    def _stage_ok(self) -> bool:
        """getDualbound / getBestSol are only safe while a transformed problem exists (a freed transform segfaults)."""
        try:
            return self.model.getStage() in (SCIP_STAGE.SOLVING, SCIP_STAGE.SOLVED)
        except Exception:                                         # noqa: BLE001
            return False

    def finalize(self) -> None:
        """Record the current incumbent and global bound if they changed (nothing outside SOLVING/SOLVED), then close the file."""
        if self._stage_ok():
            try:
                self._primal()
                self._global()
            except Exception:                                     # noqa: BLE001
                pass
        try:
            self._f.close()
        except Exception:                                         # noqa: BLE001
            pass


def attach(model, path: str, clock: Callable[[], float]) -> BoundsEventhdlr:
    """Create the handler, include it in ``model`` as ``sea_trajectory`` and return it."""
    h = BoundsEventhdlr(path, clock)
    model.includeEventhdlr(h, "sea_trajectory", "bounds trajectory (runtime-owned)")
    return h
