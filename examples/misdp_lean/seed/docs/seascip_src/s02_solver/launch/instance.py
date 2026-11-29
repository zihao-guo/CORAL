"""Run one instance from the parent: launch the pinned subprocess (``launch.sandbox``), then normalise and verify its result.

``execute(...)`` writes the program to ``<workdir>/<split>/<name>/candidate.py``, starts ``s02_solver.run.main`` through the
evaluator's launcher, kills it at T + ``GRACE``, and returns ``(InstanceResult, failures)``: the record (``report.record``) with
the verification verdict (``report.verify``) travels in ``result.scip["runtime"]["record"]``.  ``problem`` names the problem type
(``s02_solver.instance.get``), which reads the instance file and re-checks the result.
"""
from __future__ import annotations

import json
import os
import threading
import time
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from typing import List, Optional, Tuple

from common.core_models import InstanceResult
from common.slots import Slot
from common.types import EvaluationSpec
from s02_solver import instance
from s02_solver.launch.sandbox import KEEP_EDGE, read_text, run_program, truncate_output_file
from s02_solver.report import record, verify

GRACE = 5.0                         # s after T before the parent kills the run
DEADLINE_ENV = "SEASCIP_OUTER_DEADLINE"   # absolute epoch deadline of a whole evaluation (optional)
RUN_FILES = ("report.json", "sol.json", "bounds.jsonl", "scip.log", "scip_stats.json", "candidate_output.txt")


def fail(name: str, cls: str, detail: str, wall=0.0) -> InstanceResult:
    return InstanceResult(instance=name, status=cls, wall=wall, returncode=None, objective=None, fitness=None, steps=[],
                          validator=None, stderr_tail="", stdout_path="", final_source="", detail=detail, scip={})


def terminal(name: str, cls: str, detail: str) -> Tuple[InstanceResult, list]:
    return fail(name, cls, detail), [record.failure_record("runtime", None, f"{cls}: {detail}"[:300], instance=name)]


def finalize_dir(inst_wd: str, limit: int = 10 * 1024 * 1024) -> None:
    """Head/tail-truncate stdout/stderr and drop other oversized files of a finished instance directory."""
    for fn in os.listdir(inst_wd) if os.path.isdir(inst_wd) else ():
        fp = os.path.join(inst_wd, fn)
        try:
            if fn in ("stdout.txt", "stderr.txt"):
                if os.path.getsize(fp) > 2 * KEEP_EDGE + 256:
                    truncate_output_file(fp)
            elif os.path.isfile(fp) and os.path.getsize(fp) > limit:
                os.remove(fp)
        except OSError:
            pass


# ------------------------------------------------------------------------------------ instance-data cache (one read per process)
_CACHE: "OrderedDict[tuple, object]" = OrderedDict()
_LOCK = threading.Lock()
_KEY_LOCKS: dict = {}
CACHE_ENTRIES = 16


def data_cached(problem: str, path: str, sha: str):
    key = (problem, os.path.abspath(path), sha)
    with _LOCK:
        klock = _KEY_LOCKS.setdefault(key, threading.Lock())
    with klock:
        with _LOCK:
            if key in _CACHE:
                _CACHE.move_to_end(key)
                return _CACHE[key]
        data = instance.get(problem).read(path)
        with _LOCK:
            _CACHE[key] = data
            while len(_CACHE) > CACHE_ENTRIES:
                _CACHE.popitem(last=False)
        return data


# ------------------------------------------------------------------------------------ one instance

def outer_deadline() -> Optional[float]:
    try:
        return float(os.environ[DEADLINE_ENV]) or None
    except (KeyError, ValueError):
        return None


def process_run(raw, name: str, inst_wd: str, path: str, sha: str, family: str, problem: str, spec: EvaluationSpec, scorer):
    rep, y = record.read_run(inst_wd)
    verdict = []
    if rep is not None and rep.get("status") == "ok" and not raw.timed_out:
        verdict = verify.verify(rep, y, data_cached(problem, path, sha), instance.get(problem))
    rec = record.normalise(name, rep, record.Termination.from_raw(raw), spec, verdict, verify.TEXT)
    rec.provenance.update(family=family, sha256=sha)
    stderr = "\n".join(read_text(raw.stderr_path, 200_000).splitlines()[-40:])
    if rec.status != "ok":
        res = fail(name, rec.status, rec.detail, raw.wall)
        res.returncode, res.stderr_tail, res.stdout_path = raw.returncode, stderr, raw.stdout_path   # scip.log lies next to it
        if rec.provenance.get("candidate_traceback"):
            res.scip["candidate_traceback"] = rec.provenance["candidate_traceback"]
    else:
        res = scorer(raw, name, rec, rep or {}, stderr)
    rt = res.scip.setdefault("runtime", {})
    rt["record"] = rec.to_dict()
    if rec.timeout:
        rt.update(timeout=True, killed_wall=rec.killed_wall, kill_cause=rec.kill_cause)
    return res, list(rec.failures)


def execute(name, path, sha, code, workdir, split, family, problem, T, r_rep, seed, cfg, launcher, cancel, src_dir, scorer,
            postprocess=None, net_isolation=True):
    inst_wd = os.path.join(workdir, split, name)
    os.makedirs(inst_wd, exist_ok=True)
    for fn in RUN_FILES:
        try:
            os.remove(os.path.join(inst_wd, fn))
        except OSError:
            pass
    args = ["--problem", problem, "--instance", path, "--sha256", sha, "--time-limit", f"{T:g}", "--r-rep", f"{r_rep:g}",
            "--seed-shift", str(seed)]
    if code:
        cand = os.path.join(inst_wd, "candidate.py")
        with open(cand, "w") as f:
            f.write(code)
        args += ["--program", cand]
    dl = outer_deadline()
    with Slot(cfg.slot_dir, cfg.cores, deadline=dl) as core:
        t0 = time.time()
        raw = run_program(launcher, os.path.dirname(path), inst_wd, T + GRACE, core, cancel=cancel, extra_args=args,
                          deadline=dl, env_extra={"PYTHONPATH": src_dir}, net_isolation=net_isolation)
        try:
            with open(os.path.join(inst_wd, "exec_window.json"), "w") as f:
                json.dump({"instance": name, "t_start": t0, "t_end": time.time(), "core": core, "pid": raw.pid}, f)
        except OSError:
            pass
        if raw.cancelled:
            return fail(name, "cancelled", "cancelled after another instance failed", raw.wall), []
        spec = EvaluationSpec(T=float(T), r_rep=float(r_rep), seed=int(seed))
        res, fl = process_run(raw, name, inst_wd, path, sha, family, problem, spec, scorer)
        if postprocess is not None:
            postprocess(res)
    return res, fl


def collect_results(one, insts, n_workers, cancel) -> List[InstanceResult]:
    with ThreadPoolExecutor(max(1, n_workers)) as ex:
        futs = [ex.submit(one, it) for it in insts]
        out = []
        for fu in futs:
            try:
                out.append(fu.result())
            except TimeoutError:
                cancel.set()
                raise
    return out
