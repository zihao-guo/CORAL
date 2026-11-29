"""Problem types: one plain descriptor module per type in this package; ``get(name)`` returns it (docs/SOLVER.md, "Problem types").

The runtime (``run``, ``report``, ``launch``) knows only this interface.  A descriptor module provides

  NAME, SETTINGS      the type's name; the SCIP parameters it pins beyond the generic protocol ({name: value})
  REFERENCES          repo-relative files of reference results, or ()
  read(path)                         the instance file -> data (``data.sense`` is "MIN" or "MAX"); the child reads it, the parent caches it
  build(model, data)                 variables, objective and rows on the PROBLEM-stage model -> ``inst`` (``n``, ``y``, ``sense``)
  attach(model, inst, feastol, spawn, legality=True) -> Attached      the type's handlers and services (``spawn``: a context manager that
                                     lets the runtime start its own process while a program frame is on the stack)
  fingerprint(data)                  the parent's expectation of the original problem, from the file alone
  fingerprint_model(model, inst)     the original problem as SCIP holds it now
  feasible(data, y, tol)             ``y`` (instance order) is a legal solution of the original instance
  objective(data, y)                 its objective value in minimisation space
"""
from __future__ import annotations

import importlib
from typing import Callable, NamedTuple

TYPES = ("misdp", "native")


class Attached(NamedTuple):
    handlers: tuple         # names of the runtime's constraint handlers the type included ("sea_..."), () for none
    services: dict          # extra attributes of ``rt``, {} for none
    close: Callable         # called after ``optimize``
    report: Callable        # -> dict of extra fields of the report, {} for none


def get(name: str):
    if name not in TYPES:
        raise KeyError(f"unknown problem type {name!r}; the runtime knows {', '.join(TYPES)}")
    return importlib.import_module(f"s02_solver.instance.{name}")
