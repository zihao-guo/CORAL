"""Parent-side verification of one finished run: the program is trusted with nothing it reports.

``verify(report, y, data, P)`` -> list of verdict codes (empty: the result is valid); ``P`` is the problem type (``instance/<type>.py``):
  problem_changed          a fingerprint of the original problem in the report differs from the instance file's
  protocol_changed         a pinned parameter differs after the solve
  incumbent_infeasible     SCIP's incumbent, re-checked against the instance file (``P.feasible``)
  incumbent_objective      the objective of the incumbent (``P.objective``) differs from the reported primal bound
  bound_above_incumbent    the dual bound exceeds the verified incumbent
  bound_above_reference    the dual bound exceeds the best value a reference solver attained (``P.REFERENCES``)
  incumbent_below_reference  the incumbent is better than a reference solver's proven bound
An invalid instance has no result (an infinite gap); the program sees only ``TEXT[code]``, never a number (the reference values stay here).
Every tolerance here is ``protocol.TOL`` (feasibility by the problem type; objective, bounds and reference relative to max(1, |value|)).
"""
from __future__ import annotations

import csv
import functools
import math
import os

from s02_solver.run.protocol import TOL

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

TEXT = {
    "problem_changed": "the program changed the problem (a variable, the objective or a row of the instance)",
    "protocol_changed": "a protocol parameter (limits, numerics, timing, parallel, randomization, "
                        "the runtime's constraint handlers) was changed",
    "incumbent_infeasible": "the reported incumbent is not a feasible solution of the instance",
    "incumbent_objective": "the reported primal bound is not the objective value of the reported incumbent",
    "bound_above_incumbent": "the reported dual bound exceeds the objective of the incumbent",
    "bound_above_reference": "the reported dual bound is not a valid lower bound for this instance",
    "incumbent_below_reference": "the reported incumbent value is better than the proven optimum of this instance",
}


def _rel(v: float) -> float:
    return max(1.0, abs(v))


@functools.lru_cache(maxsize=4)
def reference(files: tuple) -> dict:
    """{family__stem: [(objective, dual_bound), ...]} in the ORIGINAL sense, one pair per reference row of ``files``."""
    out = {}
    for rel in files:
        path = os.path.join(REPO, rel)
        if not os.path.isfile(path):
            continue
        with open(path, newline="") as f:
            for row in csv.DictReader(f):
                stem = os.path.splitext(row["instance"])[0]                 # the file name without its extension, as ``run.main`` names it
                out.setdefault(f"{row['group']}__{stem}", []).append((float(row["objective"]), float(row["dual_bound"])))
    return out


def reference_min(files: tuple, name: str, sense: str):
    """(attainable, proven) in minimisation space, or None (no reference, or the reference rows contradict each other)."""
    rows = reference(files).get(name)
    if not rows:
        return None
    s = -1.0 if sense == "MAX" else 1.0
    prim = [s * p for p, _ in rows if abs(p) < 1e19]        # 1e19: an infinity guard
    dual = [s * d for _, d in rows if abs(d) < 1e19]
    att, prov = (min(prim) if prim else None), (max(dual) if dual else None)
    if att is not None and prov is not None and prov > att + TOL * _rel(att):
        return None
    return att, prov


def verify(rep: dict, y, data, P) -> list:
    bad = []
    expect = P.fingerprint(data)
    if any(v != expect for v in (rep.get("fingerprint") or {}).values()) or not rep.get("fingerprint"):
        bad.append("problem_changed")
    prot = rep.get("protocol") or {}
    if prot.get("differences_after_solve") or (prot.get("numerics") or {}).get("feastol") != TOL:
        bad.append("protocol_changed")
    scip = rep.get("scip") or {}
    z, L = scip.get("primal"), scip.get("dual")
    if scip.get("status") == "infeasible":
        L = math.inf                                                # a claim that no solution exists
    z_ok = False
    if z is not None:
        if y is None or not P.feasible(data, y, TOL):
            bad.append("incumbent_infeasible")
        elif abs(P.objective(data, y) - z) > TOL * _rel(z):
            bad.append("incumbent_objective")
        else:
            z_ok = True
    if L is not None and z_ok and L > z + TOL * _rel(z):
        bad.append("bound_above_incumbent")
    ref = reference_min(P.REFERENCES, rep.get("instance", ""), data.sense) if P.REFERENCES else None
    if ref is not None:
        att, prov = ref
        if L is not None and att is not None and L > att + TOL * _rel(att):
            bad.append("bound_above_reference")
        if z is not None and prov is not None and z < prov - TOL * _rel(prov):
            bad.append("incumbent_below_reference")
    return bad
