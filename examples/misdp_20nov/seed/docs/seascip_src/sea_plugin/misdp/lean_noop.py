"""``rt.lean`` without a Lean source: the whole interface of the bridge (``lean_bridge.LeanBridge``) as no-ops, and the value ``available()`` returns.  Standard library only
(pyscipopt is imported when a separator is made), so that a solve without a Lean individual loads no module of the Lean side.

``Available`` is the pair ``(ok, reason)`` that ``available()`` returns, and it is FALSY exactly when ``ok`` is False: ``if rt.lean.available():`` and
``ok, why = rt.lean.available()`` both do what they say (a plain tuple is always true, which made the first form run the Lean branch of a program in a run without a source).

``Off`` is what ``rt.lean`` is when no bridge can be built (no individual configured): the same names, signatures and return shapes as the
bridge, so a program that does not ask ``available()`` first still runs: ``sepa(...)`` is a separator that can be included and never adds anything, ``cuts(...)`` returns
``[]``, ``add(...)`` returns ``(0, False)``, ``stats`` holds zero counters (``Plugin.report`` shows them: the feedback says ``calls 0``).  A bridge that has switched itself off
answers the same way (``lean_bridge.LeanBridge``).
"""
from __future__ import annotations

from typing import Dict, List, Optional, Sequence, Tuple


class Available(tuple):
    """``(ok, reason)``; false exactly when ``ok`` is False."""
    __slots__ = ()

    def __new__(cls, ok, reason: str):
        return super().__new__(cls, (bool(ok), str(reason)))

    def __bool__(self) -> bool:
        return self[0]

    def __repr__(self) -> str:
        return f"Available(ok={self[0]}, reason={self[1]!r})"


def zero_stats() -> Dict[str, object]:
    return {"calls": 0, "cuts": 0, "rows": 0, "dropped": {}, "failures": 0, "seconds": 0.0}


def sepa_policy(freq, maxdepth, rounds, max_cuts, per_block) -> dict:
    """The ``policy`` of a separator of ``rt.lean``, the bridge's and the idle one: its five settings as integers."""
    return {"freq": int(freq), "maxdepth": int(maxdepth), "rounds": int(rounds), "max_cuts": int(max_cuts), "per_block": int(per_block)}


class Off:
    """``rt.lean`` of a run without a Lean source; ``why`` says why."""

    def __init__(self, why: str):
        self.off: Optional[str] = why
        self.mismatch: Optional[str] = None
        self.stats: Dict[str, object] = zero_stats()
        self.submitted: List = []

    @property
    def added(self) -> List:
        return self.submitted

    def available(self) -> Available:
        return Available(False, self.off)

    def sepa(self, freq: int = 1, maxdepth: int = 0, rounds: int = 1, max_cuts: int = 50, per_block: int = 8, time_limit: Optional[float] = None):
        """A ``pyscipopt.Sepa`` that never runs and never adds anything (its ``policy`` has the fields of the bridge's separator)."""
        from pyscipopt import SCIP_RESULT, Sepa
        policy = sepa_policy(freq, maxdepth, rounds, max_cuts, per_block)

        class IdleSepa(Sepa):
            def __init__(self):
                super().__init__()
                self.policy = policy

            def sepaexeclp(self):
                return {"result": SCIP_RESULT.DIDNOTRUN}

        return IdleSepa()

    def cuts(self, model, y=None, per_block: int = 8, time_limit: Optional[float] = None) -> list:
        return []

    def add(self, model, cuts: Sequence = (), owner=None) -> Tuple[int, bool]:
        return 0, False

    def close(self) -> None:
        return None
