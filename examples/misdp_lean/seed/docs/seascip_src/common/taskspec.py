"""MISDP task description (docs/SOLVER.md).

Instance lists come from ``<data root>/splits.json`` (``paths.misdp_split_stems``: train / val / test and the pilot subsets
``pilot_train``; a two-set tree has val and test only, and ``train`` means ``val``), instance files from the
``path`` of the instance record (``paths.misdp_instance_file``: ``<set>/<family>/<stem>.cbf``, legacy ``cbf/<family>/<stem>.cbf``);
the data root is the run's recorded ``data_root`` (``data.root`` of cfg/hyperparameters.yaml or ``--data-root``).  The instance
name used everywhere is ``<family>__<stem>`` (``paths.misdp_instance_dirs(split)``).
"""
from __future__ import annotations

import hashlib
import logging
import json
import os
from dataclasses import dataclass, field
from typing import Any, List, Optional

from common import paths

log = logging.getLogger("common.taskspec")
PROMPT_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "llm", "prompts")      # src/llm/prompts (taskspec.py is in common/)

TASK = "MISDP"
TIME_LIMIT_DEFAULT = 120
R_REP_DEFAULT = 5.0

MISDP_ROOT = paths.MISDP_ROOT


def file_sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


@dataclass
class InstanceMeta:
    name: str                  # family__stem
    stem: str
    family: str
    cbf: str
    split: str
    stratum: str = ""
    dim: int = 0
    nvar: int = 0
    hard: bool = False
    pilot: bool = False
    known_opt: Optional[float] = None

    @property
    def key(self) -> str:               # key of ablation.json
        return f"{self.family}/{self.stem}"


@dataclass
class TaskSpec:
    """MISDP TaskSpec: instances per split with metadata, the time limit and the report reserve."""
    root: str = MISDP_ROOT
    time_limit: int = TIME_LIMIT_DEFAULT
    r_rep: float = R_REP_DEFAULT
    task: str = TASK
    splits_doc: dict = field(default_factory=dict, repr=False)

    @classmethod
    def load(cls, root: Optional[str] = None, time_limit: int = TIME_LIMIT_DEFAULT, r_rep: float = R_REP_DEFAULT) -> "TaskSpec":
        root = root or MISDP_ROOT
        with open(os.path.join(root, "splits.json"), encoding="utf-8") as f:
            doc = json.load(f)
        from llm.prompts import builder as _B
        _B.set_r_rep(r_rep)                              # the prompts state the configured report reserve
        from llm.prompts import render as _R
        _R.set_time_limit(time_limit)                    # feedback states times also as fractions of T
        spec = cls(root=root, time_limit=int(time_limit), r_rep=float(r_rep), splits_doc=doc)
        return spec

    @classmethod
    def from_cfg(cls, cfg: Any) -> "TaskSpec":
        rt = (getattr(cfg, "seascip", None) or {}).get("runtime") or {}
        return cls.load(root=rt.get("data_root") or None, time_limit=cfg.time_limit, r_rep=cfg.r_rep)

    def stems(self, split: str) -> List[str]:
        return paths.misdp_split_stems(self.splits_doc, split)

    def n_instances(self, split: str) -> int:
        return len(self.stems(split))

    def instances(self, split: str) -> List[InstanceMeta]:
        out = []
        info = self.splits_doc["instances"]
        for stem in self.stems(split):
            i = info[stem]
            m = InstanceMeta(name=f"{i['family']}__{stem}", stem=stem, family=i["family"],
                             cbf=paths.misdp_instance_file(self.root, stem, i), split=split,
                             stratum=i.get("stratum", ""), dim=int(i.get("dim", 0)), nvar=int(i.get("nvar", 0)),
                             hard=bool(i.get("hard", False)), pilot=bool(i.get("pilot", False)),
                             known_opt=i.get("known_opt"))
            out.append(m)
        return out

    def meta(self, name: str, split: str) -> InstanceMeta:
        for m in self.instances(split):
            if m.name == name:
                return m
        raise KeyError(name)

    def _prompt(self, name: str, fallback: str) -> str:
        from llm.prompts import builder as B
        path = os.path.join(PROMPT_DIR, name)
        try:
            with open(path, encoding="utf-8") as f:
                txt = f.read()
        except OSError:
            log.warning("prompt file %s missing; using the placeholder text", name)
            return fallback
        return B.fill(txt, time_limit=self.time_limit, r_rep=f"{self.r_rep:g}").strip("\n")

    @property
    def description(self) -> str:                         # AnalysisState.description (v1/v2 TaskSpec.description)
        return self.problem_context

    @property
    def solution_output_requirements(self) -> str:
        return self._prompt("task_misdp_output.txt", (
            "The program is a plugin module defining `register(model, inst, rt)` (see the interface); the runtime writes "
            f"the report itself.  Time limit {self.time_limit} s per instance, report reserve "
            f"{self.r_rep:g} s."))

    @property
    def problem_context(self) -> str:
        return self._prompt("task_misdp_context.txt", (
            f"MISDP task: min c^T y s.t. linear rows and PSD blocks, y partly integer; T = {self.time_limit} s per "
            "instance (CBF format)."))
