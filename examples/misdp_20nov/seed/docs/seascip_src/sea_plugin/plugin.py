"""``Plugin``: what ``sea_plugin.include`` returns, the handle of one model: the problem type, the program, and (once the instance is read) ``data``,
``inst``, ``att`` (the type's handlers and services), ``rt`` (the services the program gets).

``setup(data)`` is the one place where a model is built: variables, objective and rows (``P.build``), the type's handlers and services
(``P.attach``), ``rt``, then the program's ``register(model, inst, rt)``; all in SCIP's stage PROBLEM.  A reader plugin (the type's
``include_reader``; MISDP: ``.cbf``) calls it from ``model.readProblem``; a type that SCIP reads itself (``native``) is read by ``read(path)``.
"""
from __future__ import annotations

import contextlib
import os
import types

from sea_plugin import LEAN_ENV, TOL, problem_types
from sea_plugin.services import Services


def register_of(program):
    """The ``register`` of ``program``: None, an object with ``register``, or the path of a Python file defining it."""
    if program is None:
        return None
    if hasattr(program, "register"):
        return program.register
    path = os.fspath(program)
    with open(path, encoding="utf-8") as f:
        code = f.read()
    mod = types.ModuleType("sea_program")
    mod.__file__ = path
    exec(compile(code, path, "exec"), mod.__dict__)
    if not callable(getattr(mod, "register", None)):
        raise ValueError(f"{path} defines no register(model, inst, rt)")
    return mod.register


class Plugin:
    def __init__(self, model, program, problem_name: str, lean, spawn, legality: bool):
        self.model, self.legality = model, legality
        self.P = problem_types.get(problem_name)
        self.spawn = spawn or contextlib.nullcontext
        self.lean_path = lean or os.environ.get(LEAN_ENV) or None
        self.register = register_of(program)
        self.data = self.inst = self.att = self.rt = None
        self.error = None                           # what ``setup`` raised (``read`` raises it, ``model.readProblem`` only says "unspecified error")
        self.sha256 = None                          # the sha256 of the BYTES the instance was parsed from (set by ``read``; the report carries it)
        self.expect_sha256 = None                   # the hash the caller expects (a harness sets it): other bytes are an ``InstanceMismatch``, before anything is built
        self.time_limit = None                      # rt.T; None: ``limits/time`` as it is when the program asks (a harness sets T here)
        for name, value in {**self.P.SETTINGS, "numerics/feastol": TOL}.items():      # what the problem itself needs
            model.setParam(name, value)
        self.reader = hasattr(self.P, "include_reader")     # a type with a SCIP reader plugin: ``model.readProblem`` calls ``setup``; any other type is read by ``read``
        if self.reader:
            self.P.include_reader(model, self)

    def read(self, path: str) -> None:
        """Read the instance file: through SCIP and the reader plugin, or, for a type SCIP reads itself, by the descriptor.  What ``setup`` raised is
        raised here (the exception of a reader callback reaches ``model.readProblem`` only as SCIP's "unspecified error", its traceback goes to stderr)."""
        if not self.reader:
            self.sha256 = problem_types.read_bytes(path)[1]       # SCIP opens the file itself later: this hash is of a first read (a known limit of the native type)
            self._expected(self.sha256)
            return self.setup(self.P.read(path))
        try:
            self.model.readProblem(path)
        except Exception:
            if self.error is not None:
                raise self.error
            raise

    def setup(self, data) -> None:
        try:
            self._setup(data)
        except BaseException as e:
            self.error = e
            raise

    def _expected(self, sha: str) -> None:
        if self.expect_sha256 and sha != self.expect_sha256:
            raise problem_types.InstanceMismatch(f"instance sha256 mismatch: expected {self.expect_sha256[:12]}, parsed {str(sha)[:12]}", sha)

    def _setup(self, data) -> None:
        model, P = self.model, self.P
        if self.reader:
            self.sha256 = data.sha256                       # the hash of the bytes the reader parsed (``cbf.parse_cbf``: one open, one parse of those bytes)
            self._expected(self.sha256)
        if self.inst is not None:
            raise ValueError("this model has already read an instance: use a new Model() for the next one")
        if model.getVars() or model.getConss(False):
            raise ValueError("the model already holds variables or constraints: sea_plugin reads into an empty Model(), before anything is added")
        inst = P.build(model, data)
        att = P.attach(model, inst, self.spawn, legality=self.legality)
        extra = dict(att.services)
        if hasattr(P, "lean_service"):
            extra["lean"] = P.lean_service(inst, self.lean_path, self.spawn, model)
        self.data, self.inst, self.att = data, inst, att
        self.rt = Services(model, inst, extra, self.time_limit)
        if self.register is not None:
            self.register(model, inst, self.rt)

    def lean_report(self):
        """The Lean bridge's counters (calls, cuts, rows, dropped by reason, failures, seconds, ``off`` = why it switched itself off, ``rows_added``), None when no bridge was used."""
        lean = getattr(self.rt, "lean", None)
        if hasattr(lean, "stats"):
            return {**lean.stats, "off": lean.off, "rows_added": len(lean.added), "mismatch": lean.mismatch}

    def report(self) -> dict:
        """What a run reports about the plugin after the solve: the type's handler and worker counters, and ``lean`` = ``lean_report()`` when a bridge was used."""
        out = self.att.report() if self.att is not None else {}
        lean = self.lean_report()
        if lean is not None:
            out["lean"] = lean
        return out

    def close(self) -> None:
        """After the solve: stop the helper processes."""
        if self.att is not None:
            self.att.close()
        lean = getattr(self.rt, "lean", None)
        if hasattr(lean, "close"):
            lean.close()
