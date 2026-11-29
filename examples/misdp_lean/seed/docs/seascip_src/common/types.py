"""Shared contract of the SEA-SCIP stages (a change here is a contract change for every stage).

Everything here is plain data with a JSON round-trip (``to_dict`` / ``from_dict``); this module imports nothing from the package.

* ``InstanceRecord`` -- ONE flat record per (program, instance, evaluation), produced by ``s02_solver.report.record.normalise`` and
  consumed by ``s03_evolve.fitness`` / ``promotion`` and the verification stage.  It carries the solver's own report (SCIP status,
  incumbent objective, dual bound), the termination provenance, the parent's verification verdict and the FULL failure list.
  Opt is the SCIP status ``optimal`` and feasible is a reported incumbent, both on a valid result.
* ``EvalSlot`` / ``EvaluationSpec`` -- the evaluation contract ``evaluate(program, instances, T, seed, slot, workers)``.
"""
from __future__ import annotations

import dataclasses
from dataclasses import dataclass, field
from typing import Optional

STAGES = ("smoke", "panel", "test")                 # evaluation stages; a stage never serves another one's cache entry
TIMEOUT_POLICIES = ("scored", "fatal")


def _pick(cls, d: dict) -> dict:
    names = {f.name for f in dataclasses.fields(cls)}
    return {k: v for k, v in d.items() if k in names}


class _Record:
    """JSON round-trip; unknown keys of a newer writer are ignored on load."""

    def to_dict(self) -> dict:
        return dataclasses.asdict(self)

    @classmethod
    def from_dict(cls, d: dict):
        return cls(**_pick(cls, d))


# ----------------------------------------------------------------------------- the flat instance record

@dataclass
class InstanceRecord(_Record):
    """One instance of one evaluation, as normalised from the evidence of its run.

    ``status`` is ``"ok"`` for a run the runtime could classify as an observation of the candidate (a wall-clock kill that
    is scored is also ``"ok"`` with ``timeout=True``), otherwise the failure class (``failure_class`` repeats it); a class that
    the runtime does not know stays fatal under its own name.  ``z`` / ``L`` are the REPORTED incumbent objective and global dual
    bound in minimisation space; ``bound_valid``: a finite dual bound was reported; ``valid`` / ``verdict``: the parent's
    verification of the problem, the protocol, the incumbent and the bounds (an invalid result has an infinite gap).  ``failures`` is the full failure list of the run ({fatal, tolerance: {name, ...}, ...}); ``provenance`` is free-form (family, instance sha, code sha,
    occurrence id, ...)."""
    instance: str
    status: str = "ok"
    scip_status: Optional[str] = None            # SCIP's own status string from the report ("optimal", "timelimit", ...)
    has_incumbent: bool = False                  # the run reports an incumbent
    z: Optional[float] = None                    # reported incumbent objective (min space)
    L: Optional[float] = None                    # reported global dual bound (min space)
    bound_valid: bool = False
    valid: bool = True                           # the parent's verification passed (``s02_solver.report.verify``)
    verdict: list = field(default_factory=list)  # verification codes of an invalid result
    timeout: bool = False                        # sandbox wall-clock kill (NOT SCIP's own time limit)
    kill_cause: Optional[str] = None             # "candidate_deadline" | "outer_deadline" | "cleanup_incomplete" | None (untrusted)
    killed_wall: Optional[float] = None
    failure_class: Optional[str] = None
    failures: list = field(default_factory=list)
    nodes: Optional[int] = None
    timings: dict = field(default_factory=dict)
    seed: Optional[int] = None
    T: Optional[float] = None
    stage: Optional[str] = None
    repeat: int = 0
    detail: str = ""
    provenance: dict = field(default_factory=dict)


# ----------------------------------------------------------------------------- evaluation contract

@dataclass
class EvalSlot(_Record):
    """WHERE an evaluation belongs: stage, repeat index, run and chain (or program) ids and a counter.  ``occurrence_id()`` is the
    unique name of one evaluation; the content replay key carries ``stage`` and ``repeat`` so distinct slots never share a result."""
    stage: str
    repeat: int = 0
    run: str = ""
    chain: str = ""
    counter: Optional[int] = None

    def __post_init__(self):
        if self.stage not in STAGES:
            raise ValueError(f"unknown evaluation stage {self.stage!r}; expected one of {STAGES}")
        if isinstance(self.repeat, bool) or not isinstance(self.repeat, int) or self.repeat < 0:
            raise ValueError(f"repeat must be a non-negative int, got {self.repeat!r}")

    def occurrence_id(self) -> str:
        return f"{self.run}/{self.stage}/{self.chain}/{self.repeat}/{self.counter}"


@dataclass
class EvaluationSpec(_Record):
    """The trusted facts an evaluation runs under: horizon T, report reserve, SCIP seed, slot and timeout policy."""
    T: float
    r_rep: float = 5.0
    seed: int = 0
    slot: Optional[EvalSlot] = None
    timeout_policy: str = "scored"

    def __post_init__(self):
        if isinstance(self.slot, dict):
            self.slot = EvalSlot.from_dict(self.slot)
        if self.timeout_policy not in TIMEOUT_POLICIES:
            raise ValueError(f"timeout_policy must be one of {TIMEOUT_POLICIES}, got {self.timeout_policy!r}")
