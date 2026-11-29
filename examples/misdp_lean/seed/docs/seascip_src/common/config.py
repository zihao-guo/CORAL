"""RunConfig: all hyperparameters (Table A8 + fixed decisions) of an MISDP run."""
from __future__ import annotations

import copy
import dataclasses
import json
import os
from dataclasses import dataclass, field

from . import paths

DEFAULT_EFFORT = {
    "coder": "high",
    "code_improver": "high",
    "debugger": "high",
    "planner": "high",
    "plan_improver": "high",
    "component_proposer": "medium",
    "interpreter": "medium",
    "component_improver": "medium",
}

# SEA-SCIP additions live under their own `seascip` key of run_config.json; every other field is the baseline value.
DEFAULT_SEASCIP = {
    "r_rep": 5.0,                      # report reserve: SCIP's time limit is time_limit - r_rep - setup
    "research_effort": {"formulation_analyst": "high", "researcher": "medium", "designer": "high"},
    "analysis_effort": {"state_analyst": "high", "proposer": "medium", "arbiter": "high"},
    "analysis_event_cap": 12, "analysis_task_cap": 400,
}

# The MISDP run parameters, recorded under `seascip["runtime"]`: data_root None = a run created before `data.root` existed (the
# legacy tree `paths.MISDP_ROOT`); the evolution split name.  (A run_config.json of an older run may carry a `val_split`; it is
# kept as an unused key.)
DEFAULT_SEASCIP_DATA = {"data_root": None, "train_split": "train"}

HYPERPARAMETERS = os.path.join(paths.CFG_DIR, "hyperparameters.yaml")
_HP_KEYS = {"max_loops": int, "islands": int, "local_steps": int, "time_limit": int, "debugger_attempts": int, "seed": int,
            "improvement_epsilon": float}


def _load_hp_doc(path: str | None) -> tuple[str, dict, dict, dict]:
    """(path, validated data section, evolution section, validated research section) of ``cfg/hyperparameters.yaml``."""
    import yaml
    path = path or HYPERPARAMETERS
    with open(path, encoding="utf-8") as f:
        doc = yaml.safe_load(f) or {}
    if not isinstance(doc, dict) or set(doc) != {"data", "evolution", "research"}:
        raise ValueError(f"{path}: expected exactly the top-level sections `data`, `evolution` and `research`")
    data = doc["data"]
    if not isinstance(data, dict) or set(data) != {"root"}:
        raise ValueError(f"{path}: data keys must be exactly ['root']")
    if not isinstance(data["root"], str) or not data["root"].strip():
        raise ValueError(f"{path}: data.root must be a non-empty path, got {data['root']!r}")
    res = doc["research"]
    expected = {"proposals_per_researcher", "max_turns", "reflection_rounds", "scip_source_budget", "parallel_roles"}
    if not isinstance(res, dict) or set(res) != expected:
        raise ValueError(f"{path}: research keys must be exactly {sorted(expected)}")
    for key, minimum in (("proposals_per_researcher", 1), ("max_turns", 1),
                         ("reflection_rounds", 0), ("scip_source_budget", 0)):
        if type(res[key]) is not int or res[key] < minimum:
            raise ValueError(f"{path}: research.{key} must be an integer >= {minimum}, got {res[key]!r}")
    if type(res["parallel_roles"]) is not bool:
        raise ValueError(f"{path}: research.parallel_roles must be a boolean")
    if not isinstance(doc["evolution"], dict):
        raise ValueError(f"{path}: `evolution` must be a mapping")
    return path, dict(data), doc["evolution"], dict(res)


def load_hyperparameters(path: str | None = None) -> dict:
    """The evolution defaults of ``cfg/hyperparameters.yaml`` (section ``evolution``): max_loops (programs generated), islands,
    local_steps, time_limit (seconds per instance), debugger_attempts, seed, improvement_epsilon.  A missing key, an unknown key or a
    value of the wrong type is an error (also in section ``research``); command-line options override these values.
    ``train_subset`` is a manifest under cfg/, or None for the whole evolution set."""
    path, _, evo, _ = _load_hp_doc(path)
    expected = set(_HP_KEYS) | {"train_subset"}
    if set(evo) != expected:
        raise ValueError(f"{path}: evolution keys must be exactly {sorted(expected)}, got {sorted(evo)}")
    out = {}
    for k, typ in _HP_KEYS.items():
        v = evo[k]
        if isinstance(v, bool) or not isinstance(v, (int, float)) or (typ is int and v != int(v)) or v < 0:
            raise ValueError(f"{path}: evolution.{k} must be a non-negative {typ.__name__}, got {v!r}")
        out[k] = typ(v)
    subset = evo["train_subset"]
    if subset is not None and (not isinstance(subset, str) or not subset.strip()):
        raise ValueError(f"{path}: evolution.train_subset must be a non-empty path or null")
    out["train_subset"] = subset
    return out


def load_data_root(path: str | None = None) -> str:
    """Section ``data`` of ``cfg/hyperparameters.yaml``: the MISDP data tree (``splits.json`` and the CBF files its records name) that
    is the default of ``evolve --data-root``, as an absolute normalised path (``~`` expanded, a relative path is resolved against
    the repository root).  The directory is not checked here."""
    root = os.path.expanduser(_load_hp_doc(path)[1]["root"].strip())
    if not os.path.isabs(root):
        root = os.path.join(paths.REPO_ROOT, root)
    return os.path.abspath(root)


def load_research_hyperparameters(path: str | None = None) -> dict:
    """Section ``research`` of ``cfg/hyperparameters.yaml``: ``proposals_per_researcher`` (an integer >= 1), the exact number of
    validated, mutually distinct proposals each of the three researchers must return."""
    return _load_hp_doc(path)[3]


def proposals_per_researcher(path: str | None = None) -> int:
    return load_research_hyperparameters(path)["proposals_per_researcher"]


@dataclass
class RunConfig:
    task: str = "MISDP"             # the only task (kept as the run-directory name and a recorded field)
    budget: int = 25                # programs generated by the run (CodePlan / ImproveCode calls); cfg/hyperparameters.yaml max_loops
    K: int = 3                      # number of islands
    W: int = 1                      # local visits per plan review / init
    tau: float = 0.01
    rho: float = 0.9
    C: float = 1.41
    M_dbg: int = 2                  # debug attempts per generated child
    init_dbg_cap: int = 12
    init_regen_cap: int = 3
    time_limit: int = 600
    improvement_epsilon: float = 0.002   # promotion margin on the mean log(1 + g) of the finite gaps (promotion.promotes)
    n_insp: int = 2
    n_top: int = 2
    n_anc: int = 3
    ratios: tuple = (0.1, 0.2, 0.7)  # elite, explore, exploit
    bins: int = 10
    archive_size: int = 100
    I_min: float = 0.1
    I_max: float = 0.7
    C_I: float = 2.0
    eps: float = 1e-9
    seed: int = 0
    model: str = "gpt-5.6-sol"
    effort: dict = field(default_factory=lambda: dict(DEFAULT_EFFORT))
    max_prompt_chars: int = 600_000  # ~150k tokens; leaves headroom for the model's output
    llm_timeout: int = 1800
    llm_retries: int = 3
    cores: list = field(default_factory=lambda: list(range(16, 76)))
    slot_dir: str = "/dev/shm/seascip_slots"
    net_isolation: object = "auto"   # "auto" | True | False: run candidates under `unshare -rn`
    workers: dict = field(default_factory=lambda: {"train": 5, "test": 4})
    seascip: dict = field(default_factory=lambda: copy.deepcopy(DEFAULT_SEASCIP))

    def __post_init__(self):
        if self.task != "MISDP":
            raise ValueError(f"unknown task {self.task!r}: MISDP is the only task")
        merged = copy.deepcopy(DEFAULT_SEASCIP)
        merged.update(self.seascip or {})
        rt = copy.deepcopy(DEFAULT_SEASCIP_DATA)
        rt.update(merged.get("runtime") or {})
        merged["runtime"] = rt
        re_ = dict(DEFAULT_SEASCIP["research_effort"])
        re_.update(merged.get("research_effort") or {})
        merged["research_effort"] = re_
        self.seascip = merged

    # aliases used by the CLI
    @property
    def islands(self) -> int:
        return self.K

    @property
    def local_steps(self) -> int:
        return self.W

    def with_overrides(self, islands=None, local_steps=None, **kw) -> "RunConfig":
        d = dataclasses.asdict(self)
        if islands is not None:
            d["K"] = int(islands)
        if local_steps is not None:
            d["W"] = int(local_steps)
        d.update({k: v for k, v in kw.items() if v is not None})
        return RunConfig.from_dict(d)

    def to_dict(self) -> dict:
        d = dataclasses.asdict(self)
        d["ratios"] = list(self.ratios)
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "RunConfig":
        names = {f.name for f in dataclasses.fields(cls)}
        kw = {k: v for k, v in d.items() if k in names}
        if "ratios" in kw:
            kw["ratios"] = tuple(kw["ratios"])
        if "effort" in kw:
            e = dict(DEFAULT_EFFORT)
            e.update(kw["effort"])
            kw["effort"] = e
        return cls(**kw)

    def save(self, path: str) -> None:
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        with open(path, "w") as f:
            json.dump(self.to_dict(), f, indent=1)

    @classmethod
    def load(cls, path: str) -> "RunConfig":
        with open(path) as f:
            d = json.load(f)
        return cls.from_dict(d)

    @property
    def r_rep(self) -> float:
        return float(self.seascip.get("r_rep", 5.0))

    def effort_for(self, role: str) -> str:
        return self.effort.get(role, "medium")


def web_enabled(seascip) -> bool:
    """`seascip["research_web"]` is a bool on input and the recorded {enabled, roles, ...} dict afterwards."""
    v = (seascip or {}).get("research_web", True)
    return bool(v.get("enabled", True)) if isinstance(v, dict) else bool(v)
