"""The persistent SDP worker: one fresh interpreter per instance run that solves node relaxations (``sdp.sdpi``).

Why a separate process: the native solver can overrun its own time limit or end the process (DSDP's ``exit`` is mapped to
``_exit(70)``); in a worker both cost only that solve.  The worker is ``python -I worker.py <solver file> <rfd> <wfd> <ppid>``:
it imports no package module (it loads the solver module by file path) and dies with its parent (PR_SET_PDEATHSIG).  The parent starts it with the
BLAS thread variables (``sea_plugin.THREAD_VARS``) set to 1.

Frames in both directions: ``<Q`` length + pickle.  Request ``(job, payload, limit)``; reply ``("ok", job, bytes)`` or
``("err", job, text)``.  Any problem (deadline, EOF, protocol, worker error) kills and reaps the worker; the next call starts a
new one (new pipes, so a late reply can never reach a later call).
"""
from __future__ import annotations

import contextlib
import os
import pickle
import select
import signal
import struct
import subprocess
import sys
import time

GRACE = 1.0                     # s after the solver's own limit before the worker is killed


def child_env() -> dict:
    """The environment of the worker, and of a probe that maps what the worker maps: the parent's without the ``PYTHON*`` variables, the BLAS thread counts 1."""
    from sea_plugin import THREAD_VARS                       # here, not at the top: the worker child runs this file by path and loads no module of the package
    env = {k: v for k, v in os.environ.items() if not k.startswith("PYTHON")}
    env.update({k: "1" for k in THREAD_VARS})
    return env


def _send(fd: int, obj) -> None:
    body = pickle.dumps(obj, protocol=pickle.HIGHEST_PROTOCOL)
    mv = memoryview(struct.pack("<Q", len(body)) + body)
    while mv:
        mv = mv[os.write(fd, mv):]


def _recv(fd: int, deadline: float = None):
    """One frame; None at EOF or (with ``deadline``, absolute monotonic) when the deadline passes."""
    def exact(n):
        buf = bytearray()
        while len(buf) < n:
            if deadline is not None:
                left = deadline - time.monotonic()
                if left <= 0:
                    return None
                if not select.select([fd], [], [], min(left, 0.1))[0]:
                    continue
            chunk = os.read(fd, min(n - len(buf), 1 << 20))
            if not chunk:
                return None
            buf += chunk
        return buf
    head = exact(8)
    body = None if head is None else exact(struct.unpack("<Q", head)[0])
    return None if body is None else pickle.loads(body)


# --------------------------------------------------------------------------------------------------- the parent side

class SdpWorker:
    """Parent handle; ``solve(payload, limit)`` -> ("ok", reply bytes) | ("time_limit", why) | ("failed", why)."""

    def __init__(self, solver_file: str):
        self.solver_file = solver_file
        self.proc = None
        self.req = self.resp = -1
        self.job = 0
        self.stats = {"spawns": 0, "kills": 0, "solves": 0, "seconds": 0.0}
        self.devnull = os.open(os.devnull, os.O_RDWR)            # opened before any program code runs
        self.allow_spawn = None                                  # set by the run: a context that lets the audit hook pass

    def start(self) -> None:
        if self.proc is not None:
            return
        r_req, w_req = os.pipe()
        r_resp, w_resp = os.pipe()
        env = child_env()
        argv = [sys.executable, "-I", os.path.abspath(__file__), self.solver_file, str(r_req), str(w_resp), str(os.getpid())]
        ctx = self.allow_spawn() if self.allow_spawn else contextlib.nullcontext()
        with ctx:
            self.proc = subprocess.Popen(argv, pass_fds=(r_req, w_resp), env=env, stdin=self.devnull,
                                         stdout=self.devnull)
        os.close(r_req)
        os.close(w_resp)
        self.req, self.resp = w_req, r_resp
        self.stats["spawns"] += 1

    def kill(self) -> None:
        if self.proc is None:
            return
        try:
            self.proc.kill()
        except OSError:
            pass
        self.proc.wait()
        for fd in (self.req, self.resp):
            try:
                os.close(fd)
            except OSError:
                pass
        self.proc, self.req, self.resp = None, -1, -1
        self.stats["kills"] += 1

    def solve(self, payload: bytes, limit: float):
        t0 = time.monotonic()
        try:
            self.start()
            self.job += 1
            hard = t0 + limit + GRACE
            _send(self.req, (self.job, payload, limit))
            msg = _recv(self.resp, hard)
            if msg is None:
                timed_out = time.monotonic() >= hard
                self.kill()
                return ("time_limit", "worker_killed_at_deadline") if timed_out else ("failed", "worker_exited")
            kind, job, body = msg
            if kind != "ok" or job != self.job or type(body) is not bytes:
                self.kill()
                return "failed", f"worker_error: {str(body)[:200]}"
            self.stats["solves"] += 1
            return "ok", body
        except BaseException:
            self.kill()
            raise
        finally:
            self.stats["seconds"] += time.monotonic() - t0

    def close(self) -> None:
        """The final shutdown (not counted as a kill)."""
        if self.proc is not None:
            self.kill()
            self.stats["kills"] -= 1
        if self.devnull >= 0:                                    # opened in __init__ (a program frame may not open files), closed here
            os.close(self.devnull)
            self.devnull = -1


# --------------------------------------------------------------------------------------------------- the worker side

def _serve(solver_file: str, rfd: int, wfd: int, ppid: int) -> None:
    import ctypes
    import importlib.util
    ctypes.CDLL(None).prctl(1, signal.SIGKILL, 0, 0, 0)                # PR_SET_PDEATHSIG
    if os.getppid() != ppid:
        os._exit(1)
    spec = importlib.util.spec_from_file_location("sea_sdp_solver", solver_file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    job = -1
    try:
        while True:
            req = _recv(rfd)
            if req is None:
                break
            job, payload, limit = req
            _send(wfd, ("ok", job, mod.solve(payload, limit)))
    except BaseException as e:                                              # noqa: BLE001
        try:
            _send(wfd, ("err", job, f"{type(e).__name__}: {e}"))
        except BaseException:                                               # noqa: BLE001
            pass
    os._exit(0)


if __name__ == "__main__":
    _serve(sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4]))
