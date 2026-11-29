"""Problem types: one plain descriptor module per type in this package; ``get(name)`` returns it (the descriptor interface is listed below).

The harness (``s02_solver``) and the standalone entry (``sea_plugin.include``) know only this interface.  A descriptor module provides

  NAME, SETTINGS      the type's name; the SCIP parameters the problem itself needs ({name: value}), set by ``include``
  read(path)                         the instance file -> data (``data.sense`` is "MIN" or "MAX"); the child reads it, the parent caches it.  The identity of an
                                     instance is the sha256 of the BYTES that were parsed: ``read`` opens the file once and sets ``data.sha256`` to the hash of those bytes;
                                     ``parse_bytes(raw, path)`` (optional) is the same parser on bytes already read, so that nobody opens the path a second time
                                     (``load``).  A type that lets SCIP open the file itself (``native``) has neither: its data carries no hash
  include_reader(model, plugin)      optional: includes the SCIP reader plugin of the type's instance files; ``model.readProblem(path)`` then calls
                                     ``plugin.setup(read(path))``.  A type without it (``native``) is read by ``Plugin.read``, which hashes the file and calls ``setup``
  build(model, data)                 variables, objective and rows on the PROBLEM-stage model -> ``inst`` (``n``, ``y``, ``sense``)
  attach(model, inst, spawn, legality=True) -> Attached      the type's handlers and services (``spawn``: a context manager that
                                     lets the plugin start its own process, e.g. while the harness's guard is on)
  fingerprint(data)                  the parent's expectation of the original problem, from the file alone
  fingerprint_model(model, inst, att=None)   the original problem as SCIP holds it now (``att``: the ``Attached`` of the run: the data its handler holds)
  feasible(data, y, tol)             ``y`` (instance order) is a legal solution of the original instance
  certify(data, y, tol)              optional: an exact re-check of a point ``feasible`` accepted -> object with ``status`` ("certified",
                                     "outside" or "unverified"), ``item`` (the first failing item in words) and ``to_dict()``
  objective(data, y)                 its objective value in minimisation space
"""
from __future__ import annotations

import hashlib
import importlib
from typing import Callable, NamedTuple, Optional, Tuple

_MODULES = {"misdp": "sea_plugin.misdp.problem_descriptor", "native": "sea_plugin.native_problem"}


class Attached(NamedTuple):
    handlers: tuple         # names of the plugin's constraint handlers the type included ("sea_..."), () for none
    services: dict          # extra attributes of ``rt``, {} for none
    close: Callable         # called after ``optimize``
    report: Callable        # -> dict of extra fields of the report, {} for none
    held: Callable = lambda: ""     # -> digest of the problem data the plugin's handler holds (part of the problem fingerprint), "" for none


class InstanceMismatch(ValueError):
    """The bytes that were parsed are not the instance that was expected (``found``: the sha256 hex digest of what was parsed; the message says what was expected)."""

    def __init__(self, msg: str, found: Optional[str]):
        super().__init__(msg)
        self.found = found


def read_raw(path: str) -> bytes:
    """The ONE open of an instance file: its bytes."""
    with open(path, "rb") as f:
        return f.read()


def read_bytes(path: str) -> Tuple[bytes, str]:
    """The bytes of an instance file (``read_raw``) and the sha256 of those bytes, for a caller that needs the hash before the parse."""
    raw = read_raw(path)
    return raw, hashlib.sha256(raw).hexdigest()


def load(name: str, path: str, raw: Optional[bytes] = None) -> tuple:
    """THE loading function: ``(data, sha256)`` where ``sha256`` is the hash of the bytes ``data`` was parsed from.  The file is read once (or ``raw`` is what the caller read: the
    caller hashed THOSE bytes), a type without a bytes parser (``native``) is read by its own ``read(path)`` and has no hash (None)."""
    P = get(name)
    parse = getattr(P, "parse_bytes", None)
    if parse is None:
        data = P.read(path)
        return data, None
    if raw is None:
        raw = read_raw(path)
    data = parse(raw, path)
    return data, data.sha256


def get(name: str):
    if name not in _MODULES:
        raise KeyError(f"unknown problem type {name!r}; the plugin knows {', '.join(_MODULES)}")
    return importlib.import_module(_MODULES[name])


def original_variables(model, ys):
    """``(types, obj, index, extra)`` of the original variables ``ys``: ``index`` = {name: position}, ``extra`` = how many other original variables (a program added them) have an objective coefficient."""
    index = {v.name: i for i, v in enumerate(ys)}
    extra = sum(1 for v in model.getVars() if v.name not in index and v.getObj() != 0.0)
    return [v.vtype() for v in ys], [v.getObj() for v in ys], index, extra


def linear_terms(model, c, index):
    """``(positions, values)`` of the nonzero terms of the linear constraint ``c``, by ascending position (``index`` of ``original_variables``; -1: not an original variable)."""
    pairs = sorted((index.get(k, -1), v) for k, v in model.getValsLinear(c).items() if v != 0.0)
    return [p[0] for p in pairs], [p[1] for p in pairs]


def digest(sense, types, lb, ub, obj, offset, rows, n_extra_obj=0, psd="") -> str:
    """The fingerprint digest of an original problem (also used by the other problem types); ``rows`` = [(name, lo, hi, idx, vals)]."""
    import numpy as np                                  # here, not at the top of the module: the harness's parent process imports this module and loads no numpy
    h = hashlib.sha256()                                # + 0.0 maps -0.0 (a negated MAX objective) to 0.0, as SCIP stores it
    h.update((f"{sense}|{n_extra_obj}|" + "|".join(types) + f"|{offset + 0.0!r}|{psd}").encode())
    for a in (lb, ub, obj):
        h.update((np.asarray(a, dtype=np.float64) + 0.0).tobytes())
    for name, lo, hi, idx, vals in sorted(rows, key=lambda r: r[0]):
        h.update(f"{name}|{lo + 0.0!r}|{hi + 0.0!r}".encode())
        h.update(np.asarray(idx, dtype=np.int64).tobytes())
        h.update((np.asarray(vals, dtype=np.float64) + 0.0).tobytes())
    return h.hexdigest()[:24]
