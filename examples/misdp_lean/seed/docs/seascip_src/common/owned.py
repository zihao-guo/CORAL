"""Process-local registry of the child processes THIS process launched for a known purpose (ownership is explicit, not
inferred from process groups or command lines).

``spawn(kind, launch)`` runs ``launch()`` (a ``subprocess.Popen``) and records ``{pid: (starttime, popen, kind)}`` UNDER ``LOCK`` -- the
very lock a /proc scanner holds while it scans -- so a scan can never see a child before its registration.  Kinds:
  ``evaluation``      a sandbox child of an evaluation (``s02_solver.launch.sandbox.run_program``);
  ``llm_cli``         a Codex CLI process (``llm.codex_cli``): not an evaluation process, exempt from the evaluation guards.
A child that a ``Popen`` object owns is NEVER waited for here.
Every match validates ``(pid, starttime)`` (a reused pid is another process).  After a fork the child owns nothing."""
from __future__ import annotations

import os
import threading
from typing import Callable, Dict, NamedTuple, Optional

LOCK = threading.RLock()


class Owned(NamedTuple):
    pid: int
    starttime: Optional[int]
    ref: object            # the Popen object
    kind: str


_OWNED: Dict[int, Owned] = {}


def starttime_of(pid: int, proc_root: str = "/proc") -> Optional[int]:
    """/proc/<pid>/stat field 22, None if unreadable."""
    try:
        with open(os.path.join(proc_root, str(pid), "stat"), "rb") as f:
            data = f.read()
        return int(data[data.rindex(b")") + 2:].split()[19])
    except (OSError, ValueError, IndexError):
        return None


def spawn(kind: str, launch: Callable[[], object]):
    """Launch a child and register it atomically with respect to every scan (which holds ``LOCK``)."""
    with LOCK:
        _prune()
        proc = launch()
        _OWNED[proc.pid] = Owned(proc.pid, starttime_of(proc.pid), proc, kind)
        return proc


def _prune() -> None:
    with LOCK:
        for pid, e in list(_OWNED.items()):
            if e.ref is not None and getattr(e.ref, "returncode", None) is not None:
                del _OWNED[pid]


def _reset_after_fork() -> None:
    """The forked child owns none of its parent's children, and must not inherit a lock that another thread held at the fork."""
    global LOCK
    LOCK = threading.RLock()
    _OWNED.clear()


if hasattr(os, "register_at_fork"):
    os.register_at_fork(after_in_child=_reset_after_fork)
