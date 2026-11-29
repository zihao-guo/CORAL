"""Dataclasses with JSON round-trip."""
from __future__ import annotations

import dataclasses
from dataclasses import dataclass, field
from typing import Optional


def _pick(cls, d: dict) -> dict:
    names = {f.name for f in dataclasses.fields(cls)}
    return {k: v for k, v in d.items() if k in names}


@dataclass
class Component:
    name: str
    description: str
    version: int = 1
    contributions: list = field(default_factory=list)
    active: bool = True
    history: list = field(default_factory=list)
    kind: str = ""          # "primal" | "solver" (SEA-SCIP, DESIGN 8); "" = unknown (kind checks are skipped)
    note_id: str = ""       # release-note id of the proposal the component implements (DESIGN 10)
    role: str = ""          # "bound" | "primal" | "search" | "support" (declared by the designer); "" = not declared, counts as support
    plugins: list = field(default_factory=list)   # plugin kinds the component implements (Conshdlr, Relax, Sepa, ...)

    def to_dict(self) -> dict:
        return dataclasses.asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "Component":
        return cls(**_pick(cls, d))


@dataclass
class Step:
    step: int
    strategy: str
    subgoal: str
    annotation: str
    step_type: str
    estimated_running_time: str
    reason: str

    def to_dict(self) -> dict:
        return dataclasses.asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "Step":
        return cls(**_pick(cls, d))


@dataclass
class Plan:
    plan_id: str
    island: int
    generation: int
    steps: list
    source: str = "planner"
    parent_plan_id: Optional[str] = None
    step_kinds: list = field(default_factory=list)   # per step: component kind frozen when the plan was created
    step_notes: list = field(default_factory=list)   # per step: release-note id frozen when the plan was created

    def to_dict(self) -> dict:
        d = dataclasses.asdict(self)
        d["steps"] = [s.to_dict() for s in self.steps]
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "Plan":
        d = dict(_pick(cls, d))
        d["steps"] = [s if isinstance(s, Step) else Step.from_dict(s) for s in d.get("steps", [])]
        return cls(**d)


@dataclass
class StepReport:
    k: int
    objective: Optional[float]
    fitness: float
    best_fitness_so_far: float
    cum_time: Optional[float]
    feasible: bool

    def to_dict(self) -> dict:
        return dataclasses.asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "StepReport":
        return cls(**_pick(cls, d))


@dataclass
class InstanceResult:
    instance: str
    status: str
    wall: float = 0.0
    returncode: Optional[int] = None
    objective: Optional[float] = None
    fitness: Optional[float] = None
    steps: list = field(default_factory=list)
    validator: Optional[dict] = None
    stderr_tail: str = ""
    stdout_path: str = ""
    final_source: str = ""      # "final" | "sol.json" | ""
    detail: str = ""            # human-readable failure detail
    scip: dict = field(default_factory=dict)   # the runtime's record of the run (``scip["runtime"]``: bounds, counts, plugins, verification)

    def to_dict(self) -> dict:
        d = dataclasses.asdict(self)
        d["steps"] = [s.to_dict() for s in self.steps]
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "InstanceResult":
        d = dict(_pick(cls, d))
        d["steps"] = [s if isinstance(s, StepReport) else StepReport.from_dict(s) for s in d.get("steps", [])]
        return cls(**d)


@dataclass
class EvalResult:
    ok: bool
    split: str
    F: Optional[float] = None
    mean_obj: Optional[float] = None
    instances: list = field(default_factory=list)
    failure_class: Optional[str] = None
    error_message: Optional[str] = None
    step_means: list = field(default_factory=list)
    failure_item: str = ""      # the candidate's own offending item (API name, reduction, ...) for history (DESIGN 9.3)
    n_opt: Optional[int] = None         # instances for which SCIP's own final status is optimal
    n_feasible: Optional[int] = None    # instances for which the run reports an incumbent
    n_finite: Optional[int] = None      # instances with a finite SCIP gap (``fitness``): the first part of the fitness
    mean_log_gap: Optional[float] = None   # mean of log(1 + g) over them (None without one): the second part, the promotion margin's scale
    geo_gap: Optional[float] = None     # exp(mean_log_gap) - 1, the geometric-mean gap that is shown
    fitness_identity: Optional[dict] = None

    def to_dict(self) -> dict:
        d = dataclasses.asdict(self)
        d["instances"] = [i.to_dict() for i in self.instances]
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "EvalResult":
        d = dict(_pick(cls, d))
        d["instances"] = [i if isinstance(i, InstanceResult) else InstanceResult.from_dict(i)
                          for i in d.get("instances", [])]
        return cls(**d)


@dataclass
class Program:
    pid: str
    island: int
    generation: int
    plan_id: str
    origin: str
    parent: Optional[str]
    inspirations: list
    code_path: str
    code_sha: str
    train: EvalResult
    F: float
    interp: Optional[dict] = None
    debug_attempts: int = 0
    complexity: int = 0
    diversity: float = 0.0
    budget_index: int = 0
    created: str = ""
    extra: dict = field(default_factory=dict)   # change_desc, attempt log summary, ...

    def to_dict(self) -> dict:
        d = dataclasses.asdict(self)
        d["train"] = self.train.to_dict() if self.train else None
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "Program":
        d = dict(_pick(cls, d))
        if d.get("train") is not None and not isinstance(d["train"], EvalResult):
            d["train"] = EvalResult.from_dict(d["train"])
        return cls(**d)


@dataclass
class IslandState:
    k: int
    plan: Plan
    generation: int
    parent_eligible: list
    incumbent: str
    R: float = 0.0
    V: float = 1.0
    H: float = 0.0
    n: int = 0
    plan_feedback: list = field(default_factory=list)
    archived_feedback: list = field(default_factory=list)

    def to_dict(self) -> dict:
        d = dataclasses.asdict(self)
        d["plan"] = self.plan.to_dict()
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "IslandState":
        d = dict(_pick(cls, d))
        if not isinstance(d["plan"], Plan):
            d["plan"] = Plan.from_dict(d["plan"])
        return cls(**d)


@dataclass
class LLMCall:
    call_id: str
    role: str
    effort: str
    prompt_sha: str
    prompt_path: str
    response_path: str
    ok: bool
    seconds: float = 0.0
    attempts: int = 1
    usage: Optional[dict] = None

    def to_dict(self) -> dict:
        return dataclasses.asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "LLMCall":
        return cls(**_pick(cls, d))
