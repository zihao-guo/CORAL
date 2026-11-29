"""The flat ``InstanceRecord`` of one finished run (read by ``s03_evolve.fitness`` and ``evaluate``).

``normalise(instance, report, termination, spec, verdict, texts)``, first match:
  0. a ``--no-handlers`` report (the ablation run)       -> ``infrastructure_error``: no result
  1. a report whose seed differs from the evaluation's  -> ``infrastructure_error`` (the parent's own class)
  2. a failed report: fatal under its own class (the program's error: a syntax / import / register / callback exception, a lint or protocol failure at register time)
  3. a wall-clock kill (no report)                       -> scored: status ok, ``timeout``, the kill's provenance
  4. no report                                           -> ``crash``
  5. otherwise an observation: SCIP's status, primal bound (z) and dual bound (L) of the final snapshot, plus the parent's
     verification verdict (``report.verify``): an invalid result keeps status ok, ``valid = False`` and one non-fatal failure
     entry per verdict with the fixed text, so it has no result (an infinite gap) and the program stays eligible.
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from typing import Any, List, Optional

from common.types import EvaluationSpec, InstanceRecord

INFRASTRUCTURE_CLASS = "infrastructure_error"     # produced by the PARENT only
CANCELLED = "cancelled"
_CLASS_RE = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
MAX_NONFATAL = 20


def failure_class_name(raw: Any) -> str:
    if not raw:
        return "runtime_error"
    if not isinstance(raw, str) or not _CLASS_RE.match(raw) or raw in (INFRASTRUCTURE_CLASS, CANCELLED, "ok"):
        return "invalid_failure_class"
    return raw


def failure_record(stage: str, callback: Optional[str], head: str, fatal: bool = True, tolerance: Optional[dict] = None,
                   instance: Optional[str] = None) -> dict:
    return {"stage": stage, "callback": callback, "instance": instance, "exception_head": (head or "")[:700],
            "tolerance": tolerance or {"name": None, "threshold": None, "observed": None}, "fatal": bool(fatal)}


def dedupe(records: List[dict]) -> List[dict]:
    """Fatal records plus up to MAX_NONFATAL non-fatal ones, the first per (stage, callback, tolerance name)."""
    out, seen = [], set()
    for r in records:
        if r.get("fatal"):
            out.append(r)
            continue
        key = (r.get("stage"), r.get("callback"), (r.get("tolerance") or {}).get("name"))
        if key not in seen and sum(1 for x in out if not x.get("fatal")) < MAX_NONFATAL:
            seen.add(key)
            out.append(r)
    return out


@dataclass
class Termination:
    """The sandbox's process facts (never read from files the run wrote)."""
    timed_out: bool = False
    wall: float = 0.0
    returncode: Optional[int] = None
    kill_source: Optional[str] = None
    cleanup_incomplete: bool = False

    @classmethod
    def from_raw(cls, raw: Any) -> "Termination":
        return cls(bool(getattr(raw, "timed_out", False)), float(getattr(raw, "wall", 0.0) or 0.0),
                   getattr(raw, "returncode", None), getattr(raw, "kill_source", None),
                   bool(getattr(raw, "cleanup_incomplete", False)))


def read_json(path: str):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _timeout(rec: InstanceRecord, wall: float, cause: Optional[str], head: str) -> InstanceRecord:
    rec.timeout, rec.killed_wall, rec.kill_cause, rec.detail = True, wall, cause, head
    rec.failures = [failure_record("runtime", "timeout", head, False, {"name": "timeout", "threshold": None, "observed": wall},
                                   rec.instance)]
    return rec


def _fatal(rec: InstanceRecord, cls: str, head: str, **prov) -> InstanceRecord:
    rec.status = rec.failure_class = cls
    rec.detail = head
    rec.failures = [failure_record("runtime", None, f"{cls}: {head}"[:700], True, {"name": cls, "threshold": None,
                                                                                    "observed": None}, rec.instance)]
    rec.provenance.update(prov)
    return rec


def normalise(instance: str, rep: Optional[dict], term: Termination, spec: EvaluationSpec,
              verdict: Optional[List[str]] = None, texts: Optional[dict] = None) -> InstanceRecord:
    rec = InstanceRecord(instance=instance, seed=spec.seed, T=spec.T)
    if rep is not None and rep.get("mode") == "no_handlers":
        return _fatal(rec, INFRASTRUCTURE_CLASS, "a run without the problem's constraint handlers (--no-handlers) is no result")
    if rep is not None and rep.get("status") == "ok" and rep.get("seed_shift") != spec.seed:
        return _fatal(rec, INFRASTRUCTURE_CLASS, f"the run reports SCIP seed {rep.get('seed_shift')!r}, the evaluation's is "
                                                 f"{spec.seed}")
    if rep is not None and rep.get("status") != "ok":
        cls = failure_class_name(rep.get("failure_class"))
        return _fatal(rec, cls, str(rep.get("message") or cls), candidate_traceback=rep.get("traceback") or "")
    if term.timed_out:
        return _timeout(rec, term.wall, "cleanup_incomplete" if term.cleanup_incomplete else term.kill_source,
                        f"killed after {term.wall:.1f} s wall-clock")
    if rep is None:
        return _fatal(rec, "crash", f"no report.json (exit {term.returncode})")
    scip = rep.get("scip") or {}
    rec.scip_status = scip.get("status")
    rec.z, rec.L = scip.get("primal"), scip.get("dual")
    rec.has_incumbent = rec.z is not None
    rec.bound_valid = rec.L is not None
    rec.nodes = scip.get("nodes")
    rec.timings = dict(rep.get("timing") or {})
    rec.provenance["plugins"] = rep.get("plugins") or []
    if verdict:
        rec.valid = False
        rec.verdict = list(verdict)
        rec.failures = [failure_record("verify", code, (texts or {}).get(code, code), False, {"name": code, "threshold": None,
                                                                                             "observed": None}, instance)
                        for code in verdict]
        rec.detail = "; ".join((texts or {}).get(c, c) for c in verdict)
    return rec


def record_of(x: Any) -> InstanceRecord:
    """Any instance result (``InstanceResult``, its dict, a record or a record dict) -> ``InstanceRecord``."""
    if isinstance(x, InstanceRecord):
        return x
    d = x.to_dict() if hasattr(x, "to_dict") else x
    if isinstance(d, dict) and "scip" not in d and ("has_incumbent" in d or "scip_status" in d):
        return InstanceRecord.from_dict(d)
    rt = (d.get("scip") or {}).get("runtime") or {}
    if isinstance(rt.get("record"), dict):
        return InstanceRecord.from_dict(rt["record"])
    return InstanceRecord(instance=d.get("instance"), status=d.get("status") or "ok", failure_class=rt.get("failure_class"),
                          provenance={"legacy": True})


def read_run(inst_wd: str):
    """(report, incumbent y or None) of a work directory."""
    rep = read_json(os.path.join(inst_wd, "report.json"))
    sol = read_json(os.path.join(inst_wd, "sol.json")) or {}
    return rep, sol.get("y")
