"""One run in a pinned, limited subprocess: ``taskset`` (outermost, one core), ``unshare -rn`` (no network), ``prlimit``
(address space, file size, no core dumps), a wall-clock kill of the whole process group with its provenance, and cleanup of
anything left running in the work directory."""
from __future__ import annotations

import os
import shutil
import signal
import subprocess
import sys
import time
from dataclasses import dataclass, field

from common import owned
from s02_solver import THREAD_VARS

GiB = 1 << 30
KEEP_EDGE = 1024 * 1024               # retained head / tail of stdout and stderr
FSIZE_LIMIT = 64 * 1024 * 1024        # prlimit --fsize per file


@dataclass
class RawRun:
    returncode: int | None
    wall: float
    timed_out: bool
    stdout_path: str
    stderr_path: str
    pid: int = 0
    cancelled: bool = False
    cleanup_incomplete: bool = False      # the killed process group could not be reaped within the bound
    kill_source: str | None = None        # "candidate_deadline" (the run's own limit) | "outer_deadline" (the evaluation's)
    leftovers_killed: list = field(default_factory=list)


def read_text(path: str, limit: int | None = 20 * 1024 * 1024) -> str:
    try:
        with open(path, "rb") as f:
            return f.read(limit if limit is not None else -1).decode("utf-8", errors="replace")
    except OSError:
        return ""


def truncate_output_file(path: str, keep: int = KEEP_EDGE) -> int:
    """Keep the first and last ``keep`` bytes with a marker between; returns the bytes removed."""
    try:
        size = os.path.getsize(path)
        if size <= 2 * keep:
            return 0
        with open(path, "rb") as f:
            head = f.read(keep)
            f.seek(size - keep)
            tail = f.read(keep)
        with open(path, "wb") as f:
            f.write(head + f"\n...truncated {size - 2 * keep} bytes...\n".encode() + tail)
        return size - 2 * keep
    except OSError:
        return 0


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


def run_program(code_path: str, inst_dir: str, workdir: str, timeout: float, core: int | None, python: str | None = None,
                extra_args: list | None = None, env_extra: dict | None = None, as_limit: int = 16 * GiB,
                cancel=None, net_isolation: bool = True, deadline: float | None = None) -> RawRun:
    """``python -u program.py --instance-dir D --output workdir/sol.json <extra_args>`` in ``workdir``; the process group is
    killed at ``timeout`` seconds after the spawn, or at the absolute epoch ``deadline`` if that comes first.  The child gets
    ``SEASCIP_T0`` (the parent's monotonic clock at the spawn, the origin of ``run.clock``)."""
    expiry = None if deadline is None else time.monotonic() + (deadline - time.time())
    if expiry is not None and expiry <= time.monotonic():
        raise TimeoutError("absolute deadline reached before the program was started")
    workdir = os.path.abspath(workdir)
    os.makedirs(workdir, exist_ok=True)
    prog = os.path.join(workdir, "program.py")
    if os.path.abspath(code_path) != prog:
        shutil.copyfile(code_path, prog)
    stdout_path, stderr_path = os.path.join(workdir, "stdout.txt"), os.path.join(workdir, "stderr.txt")
    cmd = (["taskset", "-c", str(core)] if core is not None else []) + (["unshare", "-rn"] if net_isolation else [])
    cmd += ["prlimit", f"--as={as_limit}", f"--fsize={FSIZE_LIMIT}", "--core=0", "--",
            python or sys.executable, "-u", "program.py", "--instance-dir", os.path.abspath(inst_dir),
            "--output", os.path.join(workdir, "sol.json")] + list(extra_args or [])
    env = dict(os.environ, PYTHONHASHSEED="0", PYTHONUNBUFFERED="1")
    env.update({v: "1" for v in THREAD_VARS})
    env.update(env_extra or {})
    with open(stdout_path, "wb") as so, open(stderr_path, "wb") as se:
        with owned.LOCK:
            t0 = time.monotonic()
            env["SEASCIP_T0"] = repr(t0)
            prev = None
            if core is not None:                       # the child inherits the calling thread's mask from its first instruction
                prev = os.sched_getaffinity(0)
                os.sched_setaffinity(0, {core})
            try:
                proc = owned.spawn("evaluation", lambda: subprocess.Popen(
                    cmd, cwd=workdir, stdout=so, stderr=se, stdin=subprocess.DEVNULL, env=env, start_new_session=True))
            finally:
                if prev is not None:
                    os.sched_setaffinity(0, prev)
        kill_at = t0 + timeout if expiry is None else min(t0 + timeout, expiry)
        source = "candidate_deadline" if (expiry is None or t0 + timeout <= expiry) else "outer_deadline"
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
    return RawRun(returncode=None if (timed_out or cancelled) else proc.returncode, wall=wall, timed_out=timed_out,
                  stdout_path=stdout_path, stderr_path=stderr_path, pid=proc.pid, cancelled=cancelled,
                  cleanup_incomplete=cleanup_incomplete, kill_source=source if timed_out else None,
                  leftovers_killed=reconcile_orphans(workdir))
