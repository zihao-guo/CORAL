"""Atomic JSON snapshots and append-only events log."""
from __future__ import annotations

import fcntl
import json
import os
import time


class TaskLocked(RuntimeError):
    pass


class RunMismatch(RuntimeError):
    """The invocation contradicts what a run directory was started with (identity, protocol parameters, environment): a
    run directory never changes them; start a new --out."""


class TaskLock:
    """Exclusive non-blocking flock on <task_dir>/.lock, held for the life of the process (or until release())."""

    def __init__(self, task_dir: str):
        os.makedirs(task_dir, exist_ok=True)
        self.path = os.path.join(task_dir, ".lock")
        self._f = None

    def acquire(self) -> "TaskLock":
        f = open(self.path, "a+")
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            f.seek(0)
            holder = f.read().strip() or "unknown"
            f.close()
            raise TaskLocked(f"{os.path.dirname(self.path)} is locked by another seascip process (pid {holder}); "
                             f"refusing to run concurrently") from None
        f.seek(0)
        f.truncate()
        f.write(str(os.getpid()))
        f.flush()
        self._f = f
        return self

    def release(self) -> None:
        if self._f is not None:
            try:
                fcntl.flock(self._f, fcntl.LOCK_UN)
            finally:
                self._f.close()
                self._f = None

    def __enter__(self):
        return self.acquire()

    def __exit__(self, *a):
        self.release()


def lock_held(task_dir: str) -> bool:
    """True if another process currently holds the task lock (probe; releases immediately if free)."""
    p = os.path.join(task_dir, ".lock")
    if not os.path.exists(p):
        return False
    with open(p, "a+") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return True
        fcntl.flock(f, fcntl.LOCK_UN)
        return False


def atomic_write_json(path: str, obj) -> None:
    d = os.path.dirname(os.path.abspath(path))
    os.makedirs(d, exist_ok=True)
    tmp = f"{path}.tmp.{os.getpid()}"
    with open(tmp, "w") as f:
        json.dump(obj, f, indent=1, sort_keys=False)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)
    try:
        fd = os.open(d, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    except OSError:
        pass


def read_json(path: str, default=None):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


class EventLog:
    def __init__(self, path: str):
        self.path = path
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)

    def _repair_tail(self) -> None:
        """A crash can leave a torn (non-newline-terminated) last record: complete it if it is valid JSON,
        otherwise truncate it, so the next append never concatenates onto it."""
        try:
            size = os.path.getsize(self.path)
        except OSError:
            return
        if size == 0:
            return
        with open(self.path, "rb+") as f:
            f.seek(-1, os.SEEK_END)
            if f.read(1) == b"\n":
                return
            f.seek(0)
            data = f.read()
            cut = data.rfind(b"\n") + 1
            try:
                json.loads(data[cut:])
                f.seek(0, os.SEEK_END)
                f.write(b"\n")
            except ValueError:
                f.truncate(cut)
            f.flush()
            os.fsync(f.fileno())

    def append(self, event: str, **fields) -> None:
        rec = {"t": time.time(), "event": event, **fields}
        self._repair_tail()
        with open(self.path, "a") as f:
            f.write(json.dumps(rec, default=str) + "\n")
            f.flush()
            os.fsync(f.fileno())

    def read(self) -> list[dict]:
        out = []
        try:
            with open(self.path) as f:
                for line in f:
                    line = line.strip()
                    if line:
                        try:
                            out.append(json.loads(line))
                        except ValueError:
                            pass  # torn last line after a crash
        except OSError:
            pass
        return out
