"""The flat ``InstanceRecord`` of one finished run (what ``s03_evolve.fitness`` scores).

``normalise(instance, report, raw, spec, verdict, texts)`` (``raw``: ``launch.RawRun``, the process facts), first match:
  0. a ``--no-handlers`` report (the ablation run)       -> ``infrastructure_error``: no result
  1. a report whose seed differs from the evaluation's  -> ``infrastructure_error`` (the parent's own class)
  2. a failed report: fatal under its own class (the program's error: a syntax / import / register / callback exception, a lint or protocol failure at register time)
  3. a wall-clock kill (no report)                       -> scored: status ok, ``timeout``, the kill's provenance
  4. no report                                           -> ``crash``
  5. otherwise an observation: SCIP's status, primal bound (z) and dual bound (L) of the final snapshot, plus the parent's
     verification verdict (``verify_result``): an invalid result keeps status ok, ``valid = False`` and one non-fatal failure
     entry per verdict with the fixed text, so it has no result (an infinite gap) and the program stays eligible.
"""
from __future__ import annotations

import re
from typing import Any, List, Optional

from common.records import EvaluationSpec, InstanceRecord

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


def failure_record(stage: str, callback: Optional[str], head: str, fatal: bool = True, tolerance: Optional[dict] = None, *, instance: str) -> dict:
    return {"stage": stage, "callback": callback, "instance": instance, "exception_head": head[:700],
            "tolerance": tolerance or {"name": None, "threshold": None, "observed": None}, "fatal": fatal}


def dedupe(records: List[dict]) -> List[dict]:
    """Fatal records plus up to MAX_NONFATAL non-fatal ones, the first per (stage, callback, tolerance name)."""
    out, seen = [], set()
    for r in records:
        if not r.get("fatal"):
            key = (r.get("stage"), r.get("callback"), (r.get("tolerance") or {}).get("name"))
            if key in seen or len(seen) >= MAX_NONFATAL:
                continue
            seen.add(key)
        out.append(r)
    return out


def _timeout(rec: InstanceRecord, wall: float, cause: Optional[str], head: str) -> InstanceRecord:
    rec.timeout, rec.killed_wall, rec.kill_cause, rec.detail = True, wall, cause, head
    rec.failures = [failure_record("runtime", "timeout", head, False, {"name": "timeout", "threshold": None, "observed": wall},
                                   instance=rec.instance)]
    return rec


def _fatal(rec: InstanceRecord, cls: str, head: str) -> InstanceRecord:
    rec.status = rec.failure_class = cls
    rec.detail = head
    rec.failures = [failure_record("runtime", None, f"{cls}: {head}", tolerance={"name": cls, "threshold": None,
                                                                                  "observed": None}, instance=rec.instance)]
    return rec


def normalise(instance: str, rep: Optional[dict], raw: Any, spec: EvaluationSpec, verdict: List[str], texts: dict) -> InstanceRecord:
    rec = InstanceRecord(instance=instance, seed=spec.seed, T=spec.T)
    if rep is not None and rep.get("mode") == "no_handlers":
        return _fatal(rec, INFRASTRUCTURE_CLASS, "a run without the problem's constraint handlers (--no-handlers) is no result")
    if rep is not None and rep.get("status") != "ok":
        cls = failure_class_name(rep.get("failure_class"))
        rec.provenance["candidate_traceback"] = rep.get("traceback") or ""
        return _fatal(rec, cls, str(rep.get("message") or cls))
    if rep is not None and rep.get("seed_shift") != spec.seed:
        return _fatal(rec, INFRASTRUCTURE_CLASS, f"the run reports SCIP seed {rep.get('seed_shift')!r}, the evaluation's is "
                                                 f"{spec.seed}")
    if raw.timed_out:
        return _timeout(rec, raw.wall, "cleanup_incomplete" if raw.cleanup_incomplete else "candidate_deadline",
                        f"killed after {raw.wall:.1f} s wall-clock")
    if rep is None:
        return _fatal(rec, "crash", f"no report.json (exit {raw.returncode})")
    scip = rep.get("scip") or {}
    rec.scip_status = scip.get("status")
    rec.z, rec.L = scip.get("primal"), scip.get("dual")
    rec.has_incumbent = rec.z is not None
    rec.bound_valid = rec.L is not None
    rec.nodes = scip.get("nodes")
    rec.provenance["plugins"] = rep.get("plugins") or []
    if verdict:
        rec.valid = False
        rec.verdict = verdict
        rec.failures = [failure_record("verify", code, texts[code], False, {"name": code, "threshold": None,
                                                                                      "observed": None}, instance=instance)
                        for code in verdict]
        rec.detail = "; ".join(texts[c] for c in verdict)
    return rec
