"""The sandbox command and ``LeanProc``: one persistent ``lean --run`` process of a frozen individual on one instance.  Standard library and numpy only (``instance_text``).

Nothing here knows where the project is: the Lean project directory, the toolchain (``kernel_identity.toolchain``) and the directory of the regenerated
module are arguments.  The process runs in a ``bwrap`` sandbox (no network, new pid / ipc / uts namespaces, a read-only view of the toolchain, the
project and the individual's module only, ``--die-with-parent``); its stderr goes to a file in the CALLER's work directory (never into the
individual's directory, which may be read-only).  ``prlimit`` limits (address space, file size) are the smallest of the value asked for and the
soft and hard limit this process already has; ``taskset`` is used only when cpus are given.  Protocol: package/lean/PROTOCOL.md.  ``LeanProc`` does not
check the gate: ``frozen_individual.frozen_ok`` / ``frozen_individual.verify_gate`` do, before it starts.

Every request has ONE deadline that covers the write of the request and the wait for the answer (the pipe to the process is non-blocking: a process
that stops reading cannot hold the caller).  An answer is accepted only when it has exactly the shape the protocol defines (``cuts``: the lines
``cut <index> <rhs> <t> <i a>*t`` with consecutive indices and variable indices below ``n``, and ``note truncated <r> to <N>``; the first block
``ready <n> <rows> <blocks>``); anything else is a ``LeanError``, and a reply that fails is not used at all.
"""
from __future__ import annotations

import math
import numbers
import os
import re
import resource
import secrets
import select
import shutil
import signal
import subprocess
import time
from fractions import Fraction
from typing import Dict, List, Optional, Sequence, Tuple

from sea_plugin.lean import kernel_identity
from sea_plugin.lean.frozen_individual import MODULE, STDERR_LOG
from sea_plugin.lean.instance_text import flat, q
from sea_plugin.lean.kernel_identity import GateError, LeanError

RUN_AS_LIMIT = 16 * 1024 ** 3        # prlimit --as of the persistent process (measured VmPeak of a run: ~6.6 GB)
GATE_AS_LIMIT = 32 * 1024 ** 3       # prlimit --as of the compile / replay / structure / syntax calls
FSIZE_LIMIT = 256 * 1024 ** 2        # prlimit --fsize: no file a sandboxed process writes exceeds this
SYSTEM_RO = ("/usr/lib/x86_64-linux-gnu", "/usr/lib64")     # the system libraries of the Lean binaries (libc, libm, ld.so)


_RATIONAL = re.compile(r"-?[0-9]+(?:/[1-9][0-9]*)?")


def limit(own: int, which: int) -> int:
    """``min(own, inherited limit)``: the child never gets more than this process has, the smaller of its soft and hard limit for ``which``
    (``resource.RLIMIT_*``; none if both are unlimited)."""
    have = [v for v in resource.getrlimit(which) if v != resource.RLIM_INFINITY]
    return min([int(own)] + have)


def bwrap() -> str:
    p = shutil.which("bwrap")
    if not p:
        raise GateError("bwrap (bubblewrap) is not installed: the gate refuses to run Lean code of an individual without its sandbox")
    return p


def sandbox_cmd(argv: Sequence[str], *, project: str, tc: Dict[str, object], ro: Sequence[Tuple[str, str]] = (), rw: Sequence[Tuple[str, str]] = (),
                lean_path: Sequence[str] = (), cpus: Optional[str] = None, as_limit: int = GATE_AS_LIMIT) -> List[str]:
    """The command line that runs ``argv`` in the sandbox.  The file-system view holds only, read-only: the toolchain, the trusted project with
    ``.lake``, the system libraries, and the ``ro`` binds; writable: only the ``rw`` binds.  No network, new pid / ipc / uts namespaces,
    ``--die-with-parent``, a cleared environment with ``LEAN_PATH`` only; the root of the view is read-only."""
    cmd: List[str] = []
    if cpus:
        cmd += ["taskset", "-c", cpus]
    cmd += ["prlimit", f"--as={limit(as_limit, resource.RLIMIT_AS)}", f"--fsize={limit(FSIZE_LIMIT, resource.RLIMIT_FSIZE)}", bwrap(),
            "--unshare-pid", "--unshare-ipc", "--unshare-uts", "--unshare-net", "--unshare-cgroup-try", "--die-with-parent", "--new-session", "--clearenv"]
    for d in SYSTEM_RO:
        if not os.path.isdir(d):
            raise GateError(f"system library directory {d} not found")
        cmd += ["--ro-bind", d, d]
    cmd += ["--symlink", "usr/lib", "/lib", "--symlink", "usr/lib64", "/lib64", "--proc", "/proc", "--dev", "/dev",
            "--ro-bind", tc["elan"], tc["elan"], "--ro-bind", project, project, "--dir", "/work"]
    for src, dst in ro:
        cmd += ["--ro-bind", src, dst]
    for src, dst in rw:
        cmd += ["--bind", src, dst]
    cmd += ["--remount-ro", "/", "--chdir", "/work", "--setenv", "LEAN_PATH", os.pathsep.join(lean_path), "--setenv", "LANG", "C.UTF-8", "--"]
    return cmd + list(argv)


class LeanProc:
    """One frozen individual on one instance: ``lean --run RunMain.lean <instance> <nonce>`` in the sandbox, kept alive; see package/lean/PROTOCOL.md.

    ``module_dir``  the directory of the regenerated module (``<frozen>/gate/regen``), bound read-only as ``/work/build``;
    ``inst_path``   the file with the instance text (``instance_text.instance_text``);
    ``project``, ``tc``  the Lean project and its toolchain (``kernel_identity.toolchain``; from the frozen directory's manifest);
    ``work_dir``    where ``lean.stderr`` is written (a directory of the caller's, not the individual's);
    ``cpus``        a ``taskset -c`` list, or None (no ``taskset``);
    ``popen``       what starts the process (``subprocess.Popen`` by default; a callable with the same signature replaces it)."""

    def __init__(self, module_dir: str, inst_path: str, *, project: str, tc: Dict[str, object], work_dir: str, cpus: Optional[str] = None,
                 startup_timeout: float = 120.0, as_limit: int = RUN_AS_LIMIT, popen=None):
        inst_path = os.path.abspath(str(inst_path))
        so = kernel_identity.core_so(project)
        if not os.path.isfile(so):
            raise GateError("the native Core library is missing: run s03_evolve.lb.individual_gate.build()")
        if not os.path.isfile(inst_path):
            raise LeanError(f"instance text {inst_path} not found")
        for d in tc["lean_path"]:                                      # type: ignore[union-attr]
            module = os.path.join(d, MODULE)
            if os.path.lexists(module):
                raise GateError(f"{module} exists: a module named like the individual's would compete with it")
        nonce = secrets.token_hex(16)
        self._prefix = (nonce + " ").encode()
        argv = [tc["lean"], "-j1", f"--load-dynlib={so}", "--run", os.path.join(project, "RunMain.lean"), "/work/inst.txt", nonce]
        # the module directory first: it holds ``Ind.olean`` and nothing else (``frozen_individual.verify_gate``), so it can only provide ``Ind``, and no other
        # directory (checked above) has one that could be found before it
        lean_path = ["/work/build"] + list(tc["lean_path"])                # type: ignore[arg-type]
        cmd = sandbox_cmd(argv, project=project, tc=tc, ro=[(inst_path, "/work/inst.txt"), (os.path.abspath(str(module_dir)), "/work/build")],
                          lean_path=lean_path, cpus=cpus, as_limit=as_limit)
        os.makedirs(work_dir, exist_ok=True)
        self._err_path = os.path.join(work_dir, STDERR_LOG)
        self._err = open(self._err_path, "wb")
        self._buf = b""
        self._ncuts = 0                                                # the cuts of this process so far (their indices are 0 .. _ncuts - 1)
        self.p = (popen or subprocess.Popen)(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self._err, bufsize=0, start_new_session=True)
        try:
            os.set_blocking(self.p.stdin.fileno(), False)               # every write has a deadline (``_send``)
            self.ready = self._block(startup_timeout)
            t = self.ready[0].split() if len(self.ready) == 1 else []
            if len(t) != 4 or t[0] != "ready" or not all(x.isdigit() for x in t[1:]):
                raise LeanError(f"the first block of the Lean process is not 'ready <n> <rows> <blocks>': {self.ready[:3]!r}")
            self.shape = (int(t[1]), int(t[2]), int(t[3]))              # the variables, rows and PSD blocks of the instance the driver loaded
        except BaseException:
            self.close()
            raise

    # -- plumbing
    def _stderr_tail(self) -> str:
        try:
            with open(self._err_path, "rb") as f:
                return f.read()[-1500:].decode("utf-8", "replace")
        except OSError:
            return ""

    def _kill(self) -> None:
        if self.p.poll() is None:
            try:
                os.killpg(self.p.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                self.p.kill()
        try:
            self.p.wait(timeout=10)
        except subprocess.TimeoutExpired:
            pass

    def _block(self, timeout: float, deadline: Optional[float] = None) -> List[str]:
        """The lines of one answer block: only lines that carry the nonce count, up to ``<nonce> done``; everything else is ignored.  ``deadline``
        (an absolute time): the end of the request that already started; default: ``timeout`` from now."""
        deadline = time.time() + timeout if deadline is None else deadline
        fd = self.p.stdout.fileno()
        lines: List[str] = []
        while True:
            pos = 0
            while True:
                k = self._buf.find(b"\n", pos)
                if k < 0:
                    break
                line, pos = self._buf[pos:k], k + 1
                if line.startswith(self._prefix):
                    body = line[len(self._prefix):].decode("utf-8", "replace")
                    if body == "done":
                        self._buf = self._buf[pos:]
                        return lines
                    lines.append(body)
            self._buf = self._buf[pos:]
            left = deadline - time.time()
            if left <= 0:
                self._kill()
                raise LeanError(f"Lean process timed out after {timeout:.0f} s (killed)")
            r, _, _ = select.select([fd], [], [], min(left, 1.0))
            if not r:
                if self.p.poll() is not None and not select.select([fd], [], [], 0)[0]:
                    raise LeanError(f"Lean process exited with code {self.p.returncode}: {self._stderr_tail()}")
                continue
            chunk = os.read(fd, 1 << 20)
            if not chunk:
                self._kill()
                raise LeanError(f"Lean process closed its output (exit code {self.p.returncode}): {self._stderr_tail()}")
            self._buf += chunk

    def _send(self, data: bytes, deadline: float, what: str = "request") -> None:
        """Write ``data`` to the process before ``deadline`` (absolute time); the process is killed and ``LeanError`` raised when it does not take it."""
        fd = self.p.stdin.fileno()
        view, done = memoryview(data), 0
        while done < len(view):
            left = deadline - time.time()
            if left <= 0:
                self._kill()
                raise LeanError(f"the Lean process did not take the {what} in time (killed)")
            _, w, _ = select.select([], [fd], [], min(left, 1.0))
            if not w:
                if self.p.poll() is not None:
                    raise LeanError(f"Lean process exited with code {self.p.returncode}: {self._stderr_tail()}")
                continue
            try:
                done += os.write(fd, view[done:done + (1 << 16)])
            except BlockingIOError:
                continue
            except OSError as ex:
                self._kill()
                raise LeanError(f"cannot write to the Lean process ({ex}): {self._stderr_tail()}")

    def _ask(self, line: str, timeout: float) -> List[str]:
        if self.p.poll() is not None:
            raise LeanError(f"Lean process is not running (exit code {self.p.returncode}): {self._stderr_tail()}")
        deadline = time.time() + timeout                               # ONE deadline for the write and the answer
        self._send((line + "\n").encode(), deadline)
        lines = self._block(timeout, deadline)
        for ln in lines:
            if ln.startswith("error "):
                raise LeanError("Lean process: " + ln[6:])
        return lines

    # -- requests
    def _rational(self, tok: str) -> Fraction:
        if not _RATIONAL.fullmatch(tok):
            raise LeanError(f"not a rational number in the answer: {tok[:40]!r}")
        try:
            return Fraction(tok)
        except ValueError as ex:                                       # a number beyond Python's integer size limit, say
            raise LeanError(f"unreadable number in the answer: {tok[:40]!r} ({type(ex).__name__})")

    def cuts(self, x, eig, timeout: float = 60.0) -> list:
        """Hand the relaxation point ``x`` and, per block, ``[(eigenvalue, vector), ...]`` to the individual (floats go as their exact
        value, ``Fraction`` / ``int`` as they are); returns the NEW cuts ``[(index, {var: Fraction}, rhs)]`` (``sum coef[i] * y_i >= rhs``, the variables in
        increasing order, no zero coefficient; the index is global across requests: 0, 1, 2, ...).  The whole answer is validated first
        (see the module docstring); one violation is a ``LeanError`` and no cut of that answer is returned."""
        xs = flat(x)
        toks = ["cuts", str(len(xs))] + [q(v) for v in xs] + [str(len(eig))]
        for blk in eig:
            toks.append(str(len(blk)))
            for lam, vec in blk:
                v = flat(vec)
                toks += [q(lam), str(len(v))] + [q(t) for t in v]
        n = self.shape[0]
        out = []
        for ln in self._ask(" ".join(toks), timeout):
            t = ln.split()
            if len(t) == 5 and t[0] == "note" and t[1] == "truncated" and t[3] == "to" and t[2].isdigit() and t[4].isdigit():
                continue
            if len(t) < 4 or t[0] != "cut" or not t[1].isdigit() or not t[3].isdigit():
                raise LeanError(f"unexpected line in the answer to cuts: {ln[:80]!r}")
            idx, k = int(t[1]), int(t[3])
            if idx != self._ncuts + len(out):
                raise LeanError(f"cut index {idx} where {self._ncuts + len(out)} was due")
            if len(t) != 4 + 2 * k:
                raise LeanError(f"cut {idx} announces {k} terms and has {(len(t) - 4) / 2:g}")
            coef: Dict[int, Fraction] = {}
            for j in range(k):
                if not t[4 + 2 * j].isdigit() or (i := int(t[4 + 2 * j])) >= n:
                    raise LeanError(f"cut {idx}: variable {t[4 + 2 * j][:20]!r} is not an index below {n}")
                coef[i] = coef.get(i, 0) + self._rational(t[5 + 2 * j])
            out.append((idx, {i: a for i, a in sorted(coef.items()) if a != 0}, self._rational(t[2])))
        self._ncuts += len(out)
        return out

    def bound(self, weights, timeout: float = 60.0):
        """``weights``: ``{("row", j, "lo"|"hi"): w, ("var", i, "lo"|"hi"): w, ("cut", index): w}``, ``w >= 0``: a ``Fraction``, an ``int``
        or a float (sent as its exact value; a ``Fraction`` is sent as ``numerator/denominator``, never through a float).  ``j`` is the
        row index of ``data.B`` (the order of the instance text), ``index`` the cut index returned by ``cuts``.  Returns a ``Fraction``
        (a lower bound on the objective INCLUDING the offset ``d``, proved by the kernel for every point within the tolerance of the instance text:
        the sides of rows and variable bounds are relaxed by ``beta``, see package/lean/PROTOCOL.md) or ``None`` (reason in ``last_bound_reason``).  No cut
        is needed: weights on rows and variable sides alone give a bound."""
        items: List[str] = []
        for key, w in weights.items():
            if not isinstance(w, numbers.Rational):
                w = float(w)
                if not math.isfinite(w):
                    raise ValueError(f"non-finite weight for {key!r}")
            if w == 0:
                continue
            if key[0] in ("row", "var"):
                if key[2] not in ("lo", "hi"):
                    raise ValueError(f"bad side in {key!r}")
                items.append(f"{key[0]} {int(key[1])} {key[2]} {q(w)}")
            elif key[0] == "cut":
                items.append(f"cut {int(key[1])} {q(w)}")
            else:
                raise ValueError(f"bad key {key!r}")
        lines = self._ask(f"bound {len(items)} " + " ".join(items), timeout)
        t = lines[0].split() if len(lines) == 1 else []
        if len(t) < 2 or t[0] != "bound":
            raise LeanError(f"no single bound line in the answer: {lines[:3]!r}")
        self.last_bound_reason = " ".join(t[2:]) if t[1] == "none" else ""
        return None if t[1] == "none" else self._rational(t[1])

    def dump(self, timeout: float = 120.0) -> str:
        """The instance as the driver holds it (canonical text)."""
        return "\n".join(self._ask("dump", timeout)) + "\n"

    def info(self) -> dict:
        """What the kernel derived from the tolerance of the instance, as exact ``Fraction``: ``{"tol", "zero", "tolB", "tolI", "sigma": [per block]}``."""
        out: dict = {"sigma": []}
        for ln in self._ask("info", 60.0):
            t = ln.split()
            if t and t[0] == "tol":
                out["tol"], out["zero"] = Fraction(t[1]), Fraction(t[2])
            elif t and t[0] in ("tolB", "tolI"):
                out[t[0]] = Fraction(t[1])
            elif t and t[0] == "sigma":
                out["sigma"].append(Fraction(t[2]))
        return out

    def ping(self) -> bool:
        return self._ask("ping", 30.0) == ["pong"]

    def _lean_pid(self) -> int:
        """Host pid of the ``lean`` process inside the sandbox (a descendant of the bwrap process), 0 if none."""
        todo, seen = [self.p.pid], set()
        while todo:
            pid = todo.pop()
            if pid in seen:
                continue
            seen.add(pid)
            try:
                with open(f"/proc/{pid}/comm") as f:
                    if f.read().strip() == "lean":
                        return pid
                for t in os.listdir(f"/proc/{pid}/task"):
                    with open(f"/proc/{pid}/task/{t}/children") as f:
                        todo += [int(x) for x in f.read().split()]
            except OSError:
                continue
        return 0

    def proc_status(self) -> Dict[str, int]:
        """VmPeak, VmRSS, RssAnon, RssFile (kB) of the Lean process ({} if gone)."""
        pid = self._lean_pid()
        out: Dict[str, int] = {}
        try:
            with open(f"/proc/{pid}/status") as f:
                for ln in f:
                    k = ln.split(":")[0]
                    if k in ("VmPeak", "VmRSS", "RssAnon", "RssFile"):
                        out[k] = int(ln.split()[1])
        except OSError:
            pass
        return out

    def rss_kb(self) -> int:
        """Resident set size of the Lean process in kB (0 if gone)."""
        return self.proc_status().get("VmRSS", 0)

    def close(self) -> None:
        try:
            if self.p.poll() is None:
                try:
                    self._send(b"quit\n", time.time() + 3, "quit")      # a process that does not read is killed below
                    self.p.wait(timeout=3)
                except Exception:
                    self._kill()
        finally:
            for f in (self.p.stdin, self.p.stdout, self._err):
                try:
                    f.close()
                except Exception:
                    pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
