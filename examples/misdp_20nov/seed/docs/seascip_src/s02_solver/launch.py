"""The parent side of a solve: one instance in a pinned, limited subprocess, then the verified record of its result.

``execute(...)`` writes the program to ``<workdir>/<split>/<name>/candidate.py``, starts ``s02_solver.solve`` through the
evaluator's launcher in a subprocess (``run_program``), kills it at T + ``GRACE``, and returns ``(InstanceResult, failures)``: the record
(``normalize_result.py``) with the verification verdict (``verify_result.py``) travels in ``result.scip["runtime"]["record"]``.  ``problem`` names the problem
type (``sea_plugin.problem_types.get``), which reads the instance file and re-checks the result.

``run_program`` runs one command in a pinned, limited subprocess: ``taskset`` (outermost, one core), ``unshare -rn`` (no network), ``prlimit``
(address space, file size, no core dumps), a wall-clock kill of the whole process group with its provenance, and cleanup of
anything left running in the work directory.

One lock (``SPAWN_LOCK``) surrounds starting a child process: ``run_program`` holds it while it sets the CPU mask the child inherits and starts the
child, so that no other launch happens in between; it waits for the child outside the lock.  A second lock guards the instance-data cache (``data_cached``).
"""
from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import List, Optional, Tuple

from common import cpus
from common.cpus import Slot
from common.files import read_json
from common.records import EvaluationSpec, InstanceResult
from s02_solver import normalize_result, verify_result
from s02_solver.scip_protocol import GRACE
from sea_plugin import THREAD_VARS, problem_types as problems

GiB = 1 << 30
FSIZE_LIMIT = 64 * 1024 * 1024        # prlimit --fsize per file
KEEP_EDGE = 1024 * 1024             # retained head / tail of stdout and stderr
KEEP_FILE_BYTES = 10 * 1024 * 1024   # any other file of a finished instance directory above this size is removed
STDERR_READ_BYTES = 200_000          # how much of the child's stderr the parent reads for the failure text
RUN_FILES = ("report.json", "sol.json", "bounds.jsonl", "scip.log", "scip_stats.json", "candidate_output.txt", "exec_window.json")     # what ``execute`` removes before a run

SPAWN_LOCK = threading.Lock()         # held while a child is started and the CPU mask it inherits is set


@dataclass
class RawRun:
    returncode: int | None
    wall: float
    timed_out: bool
    stdout_path: str
    stderr_path: str
    pid: int
    cancelled: bool
    cleanup_incomplete: bool      # the killed process group could not be reaped within the bound
    core: int | None              # the one logical CPU the whole process tree was pinned to
    t_start: float                # the wall-clock window of the solve (epoch seconds)
    t_end: float
    observed: dict                # what ``cpus.Observer`` saw of the tree: the Cpus_allowed_list values, the processes, any outside the CPU


def read_text(path: str) -> str:
    try:
        with open(path, "rb") as f:
            return f.read(STDERR_READ_BYTES).decode("utf-8", errors="replace")
    except OSError:
        return ""


def reconcile_orphans(run_dir: str) -> list:
    """SIGKILL every process whose cwd is inside ``run_dir`` (leftovers of a crashed run); returns their pids."""
    wd, me, killed = os.path.realpath(run_dir), os.getpid(), []
    for name in os.listdir("/proc"):
        if not name.isdigit() or int(name) == me:
            continue
        try:
            cwd = os.path.realpath(os.readlink(f"/proc/{name}/cwd"))
        except OSError:
            continue
        if cwd == wd or cwd.startswith(wd + os.sep):
            try:
                os.kill(int(name), signal.SIGKILL)
                killed.append(int(name))
            except OSError:
                pass
    return killed


def run_program(code_path: str, inst_dir: str, workdir: str, timeout: float, core: int | None,
                extra_args: list | None = None, env: dict | None = None,
                cancel=None, *, net_isolation: bool, hold_fds: tuple = ()) -> RawRun:
    """``python -u program.py --instance-dir D --output workdir/sol.json <extra_args>`` in ``workdir`` (``D`` = ``inst_dir``, which the child does not read: see ``solve.py``); the process group is
    killed at ``timeout`` seconds after the spawn.  The child gets
    ``SEASCIP_T0`` (the parent's monotonic clock at the spawn, the origin of the run clock of ``solve.py``).  ``hold_fds``: descriptors the solver inherits (the CPU slot's locks, ``Slot.fds``):
    the locks live as long as the solver does, and the solver dies with this process (a killed parent frees its core only when its solver is gone).  The child's environment is the process environment
    with the fixed variables of the run and then the keys of ``env`` set (a key mapped to None is removed): nothing is written to ``os.environ``,
    so concurrent runs cannot see each other's values."""
    workdir = os.path.abspath(workdir)
    os.makedirs(workdir, exist_ok=True)
    prog = os.path.join(workdir, "program.py")
    if os.path.abspath(code_path) != prog:
        shutil.copyfile(code_path, prog)
    stdout_path, stderr_path = os.path.join(workdir, "stdout.txt"), os.path.join(workdir, "stderr.txt")
    cmd = (["taskset", "-c", str(core)] if core is not None else []) + (["unshare", "-rn"] if net_isolation else [])
    cmd += ["prlimit", f"--as={16 * GiB}", f"--fsize={FSIZE_LIMIT}", "--core=0", "--",
            sys.executable, "-u", "program.py", "--instance-dir", os.path.abspath(inst_dir),
            "--output", os.path.join(workdir, "sol.json")] + (extra_args or [])
    child_env = dict(os.environ, PYTHONHASHSEED="0", PYTHONUNBUFFERED="1")
    child_env.update({v: "1" for v in THREAD_VARS})
    for key, value in (env or {}).items():
        if value is None:
            child_env.pop(key, None)
        else:
            child_env[key] = str(value)
    with open(stdout_path, "wb") as so, open(stderr_path, "wb") as se:
        with SPAWN_LOCK:
            t0 = time.monotonic()
            child_env["SEASCIP_T0"] = repr(t0)
            prev = None
            if core is not None:                       # the child inherits the calling thread's mask from its first instruction
                prev = os.sched_getaffinity(0)
                os.sched_setaffinity(0, {core})
            try:
                die = cpus.die_with_parent()
                proc = subprocess.Popen(cmd, cwd=workdir, stdout=so, stderr=se, stdin=subprocess.DEVNULL, env=child_env, start_new_session=True,
                                        pass_fds=hold_fds, preexec_fn=die)
            finally:
                if prev is not None:
                    os.sched_setaffinity(0, prev)
        t_start = time.time()
        observer = cpus.Observer(proc.pid, core)
        observer.sample()
        next_sample = time.monotonic() + 1.0
        kill_at = t0 + timeout
        timed_out = cancelled = cleanup_incomplete = False
        while True:
            left = kill_at - time.monotonic()
            if left <= 0:
                timed_out = proc.poll() is None
                break
            try:
                proc.wait(timeout=min(0.05, left))
                break
            except subprocess.TimeoutExpired:
                if time.monotonic() >= next_sample:                    # a helper that starts later (the node SDP worker, the Lean process) is seen at the next sample
                    observer.sample()
                    next_sample = time.monotonic() + 1.0
                if cancel is not None and cancel.is_set():
                    cancelled = True
                    break
        if timed_out or cancelled:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass
            try:
                proc.wait(timeout=5.0)
            except subprocess.TimeoutExpired:
                cleanup_incomplete = True
        wall = time.monotonic() - t0
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass
    reconcile_orphans(workdir)
    return RawRun(returncode=None if (timed_out or cancelled) else proc.returncode, wall=wall, timed_out=timed_out,
                  stdout_path=stdout_path, stderr_path=stderr_path, pid=proc.pid, cancelled=cancelled,
                  cleanup_incomplete=cleanup_incomplete, core=core, t_start=t_start, t_end=time.time(), observed=observer.result())


def fail(name: str, cls: str, detail: str, wall=0.0) -> InstanceResult:
    return InstanceResult(instance=name, status=cls, wall=wall, detail=detail)


def terminal(name: str, cls: str, detail: str) -> Tuple[InstanceResult, list]:
    return fail(name, cls, detail), [normalize_result.failure_record("runtime", None, f"{cls}: {detail}"[:300], instance=name)]


def finalize_dir(inst_wd: str) -> None:
    """Head/tail-truncate stdout/stderr and drop other oversized files of a finished instance directory."""
    for fn in os.listdir(inst_wd) if os.path.isdir(inst_wd) else ():
        fp = os.path.join(inst_wd, fn)
        try:
            if fn in ("stdout.txt", "stderr.txt"):
                size = os.path.getsize(fp)
                if size > 2 * KEEP_EDGE + 256:
                    with open(fp, "rb") as f:
                        head = f.read(KEEP_EDGE)
                        f.seek(size - KEEP_EDGE)
                        tail = f.read(KEEP_EDGE)
                    with open(fp, "wb") as f:
                        f.write(head + f"\n...truncated {size - 2 * KEEP_EDGE} bytes...\n".encode() + tail)
            elif os.path.isfile(fp) and os.path.getsize(fp) > KEEP_FILE_BYTES:
                os.remove(fp)
        except OSError:
            pass


# ------------------------------------------------------------------------------------ instance-data cache (one read per process)
_CACHE: "OrderedDict[tuple, object]" = OrderedDict()
_CACHE_LOCK = threading.Lock()         # guards ``_CACHE`` and ``_KEY_LOCKS``; a parse runs under the lock of its own key only
_KEY_LOCKS: dict = {}
CACHE_ENTRIES = 16


def data_cached(problem: str, path: str, sha: str):
    """``(data, sha256)``: the instance as the PARENT read it.  The file is opened once; the hash is that of the bytes read, it must be the expected ``sha`` (``InstanceMismatch``
    otherwise) and it is the key of the cache; the same bytes are parsed on a miss.  The result of a hash is what a record is checked against, never the path."""
    raw, h = problems.read_bytes(path)
    if sha and h != sha:
        raise problems.InstanceMismatch(f"instance sha256 mismatch: expected {sha[:12]}, the parent read {h[:12]}", h)
    key = (problem, h)
    with _CACHE_LOCK:
        klock = _KEY_LOCKS.get(key)
        if klock is None:
            klock = _KEY_LOCKS[key] = threading.Lock()
    with klock:
        with _CACHE_LOCK:
            if key in _CACHE:
                _CACHE.move_to_end(key)
                return _CACHE[key], h
        data, _ = problems.load(problem, path, raw)
        del raw
        with _CACHE_LOCK:
            _CACHE[key] = data
            while len(_CACHE) > CACHE_ENTRIES:
                _CACHE.popitem(last=False)
        return data, h


def instance_verdict(rep: Optional[dict], expected: str, parent: Optional[str]) -> list:
    """The verdict codes about the identity of the instance: the child's hash (``report.json``: the bytes its reader parsed), the parent's (the bytes it parsed) and the
    expected one (the record of the data tree) must be ONE value.  ``parent`` None: the parent's read failed."""
    child = (rep or {}).get("sha256")
    if parent is None or (expected and parent != expected) or (child and child != parent) or (expected and child != expected):
        return [verify_result.INSTANCE_MISMATCH]
    return []


# ------------------------------------------------------------------------------------ one instance

def execution_of(name: str, raw: RawRun) -> dict:
    """What a solve records of where and when it ran: the one logical CPU of its process tree (and that CPU's hyperthreads), the wall-clock window of the
    run, and what ``common.cpus.Observer`` saw of the tree (``scripts/check_pinning.py`` reads it)."""
    core = raw.core
    return {"instance": name, "cpu": core, "core": core, "siblings": list(cpus.siblings(core)) if core is not None else [], "t_start": raw.t_start,
            "t_end": raw.t_end, "pid": raw.pid, "observed": raw.observed}


def process_run(raw, name: str, inst_wd: str, path: str, sha: str, family: str, problem: str, spec: EvaluationSpec, scorer):
    rep = read_json(os.path.join(inst_wd, "report.json"))
    y = (read_json(os.path.join(inst_wd, "sol.json")) or {}).get("y")
    verdict, notes = [], {}
    if rep is not None and rep.get("status") == "ok" and not raw.timed_out:
        try:
            data, parent = data_cached(problem, path, sha)
        except (problems.InstanceMismatch, OSError) as e:       # the file is not the expected one any more (or not there): no verification is possible
            parent = getattr(e, "found", None)
        verdict = instance_verdict(rep, sha, parent)
        if not verdict:
            verdict = verify_result.verify(rep, y, data, problems.get(problem), notes)
        notes["sha256_child"], notes["sha256_parent"] = rep.get("sha256"), parent
    rec = normalize_result.normalise(name, rep, raw, spec, verdict, verify_result.TEXT)
    primal = notes.pop("primal", None)                   # the exact objective rounded up: the provenance has it as ``certify.primal``
    rec.provenance.update(family=family, sha256=sha, **notes)
    if rec.valid and primal is not None:                 # a valid record reports the verified incumbent's EXACT objective rounded up, not SCIP's float sum
        rec.provenance["primal_reported"], rec.z = rec.z, primal
    elif not rec.valid and rec.z is not None:            # a rejected objective is never a value that a comparison or a prompt can use
        rec.provenance["primal_unverified"], rec.z = rec.z, None
    stderr = "\n".join(read_text(raw.stderr_path).splitlines()[-40:])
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
        rt.update(timeout=True, killed_wall=rec.killed_wall)
    return res, rec.failures


def execute(name, path, sha, code, workdir, split, family, problem, T, r_rep, seed, cfg, launcher, cancel, src_dir, scorer,
            postprocess=None, net_isolation=True, env=None):
    """Run one instance with one program and return ``(InstanceResult, failures)``.  ``env``: environment variables of the child only (a key
    mapped to None is removed), e.g. ``SEA_LEAN_INDIVIDUAL`` (the frozen Lean individual) and ``SEA_READ_DIRS`` (more directories the plugin
    reads); ``PYTHONPATH`` is ``src_dir``'s and cannot be set here."""
    if env and "PYTHONPATH" in env:
        raise ValueError("PYTHONPATH of a candidate run is src_dir, not an environment option")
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
    slot = Slot(cfg.slot_dir, cpus.pool(cfg.cores))
    with slot as core:
        raw = run_program(launcher, os.path.dirname(path), inst_wd, T + GRACE, core, cancel=cancel, extra_args=args,
                          env={**(env or {}), "PYTHONPATH": src_dir}, net_isolation=net_isolation, hold_fds=slot.fds)
        try:
            with open(os.path.join(inst_wd, "exec_window.json"), "w") as f:
                json.dump(execution_of(name, raw), f)
        except OSError:
            pass
        if raw.cancelled:
            return fail(name, normalize_result.CANCELLED, "cancelled after another instance failed", raw.wall), []
        spec = EvaluationSpec(T=T, seed=seed)
        res, fl = process_run(raw, name, inst_wd, path, sha, family, problem, spec, scorer)
        if postprocess is not None:
            postprocess(res)
    return res, fl


def collect_results(one, insts, n_workers) -> List[InstanceResult]:
    with ThreadPoolExecutor(max(1, n_workers)) as ex:
        futs = [ex.submit(one, it) for it in insts]
        return [fu.result() for fu in futs]
