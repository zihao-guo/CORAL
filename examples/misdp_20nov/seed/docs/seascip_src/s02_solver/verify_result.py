"""Parent-side verification of one finished run: the program is trusted with nothing it reports.

``verify(report, y, data, P, notes=None)`` -> list of verdict codes (empty: the result is valid); ``P`` is the problem type (``sea_plugin.problem_types.get``);
``notes`` (a dict) receives the details of the exact check of the incumbent, if the type has one:
  problem_changed          a fingerprint of the original problem in the report differs from the instance file's
  protocol_changed         a pinned parameter differs after the solve
  incumbent_infeasible     SCIP's incumbent, re-checked against the instance file (``P.feasible``, in floats)
  incumbent_outside_feas   the float test accepts the incumbent but its exact re-check (``P.certify``, rational arithmetic with the same
                           tolerances) finds a violated bound, row, integrality or semidefinite block
  incumbent_unverified     the exact re-check did not finish in its time budget, or raised: the incumbent is not counted
  incumbent_objective      the objective of the incumbent differs from the reported primal bound; the objective is the EXACT one of the
                           certificate (``P.certify``) when the type has one, else ``P.objective``
  bound_above_incumbent    the dual bound exceeds the verified incumbent (its exact objective)
  bound_above_reference    the dual bound exceeds the best value a reference solver attained (``REFERENCES``)
  incumbent_below_reference  the incumbent is better than a reference solver's proven bound
An invalid instance has no result (an infinite gap); the program sees only ``TEXT[code]``, never a number (the reference values stay here).
Every tolerance here is ``scip_protocol.TOL`` (feasibility by the problem type; objective, bounds and reference relative to max(1, |value|)).
"""
from __future__ import annotations

import csv
import functools
import math
import os
from fractions import Fraction

from common.paths import REPO_ROOT as REPO
from s02_solver.scip_protocol import TOL, reportable

# repo-relative files of the reference solver's results, per problem type (``bound_above_reference``, ``incumbent_below_reference``)
REFERENCES = {"misdp": ("res/baseline/misdp/scipsdp440_3600s/results.csv", "res/baseline/misdp/scipsdp440_600s/results.csv")}

LEAN_MISMATCH = "lean_individual_mismatch"      # the report says (lean.mismatch) that the Lean bridge found another individual than the one the run recorded: the parent's code
INSTANCE_MISMATCH = "instance_mismatch"        # the child's hash, the parent's hash and the expected hash of the instance are not one value
TEXT = {
    INSTANCE_MISMATCH: "the instance the run solved is not the instance that was expected: the sha256 of the bytes the run parsed, of the bytes the evaluation parsed and the sha256 of the "
                       "data tree's record are not one value (the file changed while it was evaluated, or it is not the file of the record)",
    "problem_changed": "the program changed the problem (a variable, the objective or a row of the instance)",
    "protocol_changed": "a protocol parameter (limits, numerics, timing, parallel, randomization, "
                        "the runtime's constraint handlers) was changed",
    "incumbent_infeasible": "the reported incumbent is not a feasible solution of the instance",
    "incumbent_outside_feas": "the reported incumbent passes the floating-point feasibility test, but recomputed exactly (rational arithmetic, "
                              "no rounding) it violates a bound, a row, integrality or a semidefinite block by more than the tolerance; "
                              "rounding in the floating-point test hid the violation",
    "incumbent_unverified": "the reported incumbent could not be verified exactly in the time allowed for the check (its semidefinite "
                            "blocks are large or lie on the edge of the feasible set), so it does not count as a solution",
    "incumbent_objective": "the reported primal bound is not the objective value of the reported incumbent",
    "bound_above_incumbent": "the reported dual bound exceeds the objective of the incumbent",
    "bound_above_reference": "the reported dual bound is not a valid lower bound for this instance",
    "incumbent_below_reference": "the reported incumbent value is better than the proven optimum of this instance",
    LEAN_MISMATCH: "the Lean individual that the candidate run used (the directory it found) is not the one this run recorded: its manifest, its regenerated "
                   "code or its kernel differs from the recorded identity, so what the run reports is not the result of the recorded individual",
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
                stem = os.path.splitext(row["instance"])[0]                 # the file name without its extension, as ``solve`` names it
                out.setdefault(f"{row['group']}__{stem}", []).append((float(row["objective"]), float(row["dual_bound"])))
    return out


def reference_min(files: tuple, name: str, sense: str):
    """(attainable, proven) in minimisation space, or None (no reference, or the reference rows contradict each other)."""
    rows = reference(files).get(name)
    if not rows:
        return None
    s = -1.0 if sense == "MAX" else 1.0
    prim = [s * p for p, _ in rows if reportable(p)]
    dual = [s * d for _, d in rows if reportable(d)]
    att, prov = (min(prim) if prim else None), (max(dual) if dual else None)
    if att is not None and prov is not None and prov > att + TOL * _rel(att):
        return None
    return att, prov


def primal_reference(name: str, recs: dict):
    """The best known primal value, in minimisation space, of the MISDP instance ``name`` (``family__stem``) of a data tree whose instance records are ``recs`` (``paths.misdp_records``;
    the sense is the record's, ``MIN`` for an instance the records do not name or that has none), or None: no reference row, rows that contradict each other, or no primal value.  An instance
    that has one is an instance the Lean line can measure."""
    ref = reference_min(REFERENCES["misdp"], name, (recs.get(name.split("__", 1)[1]) or {}).get("sense", "MIN"))
    return None if ref is None else ref[0]


class _Failed:
    """The exact check itself raised: no verdict (``unverified``), whatever the exception was."""
    status = "unverified"

    def __init__(self, exc: Exception):
        self.error = type(exc).__name__

    def to_dict(self) -> dict:
        return {"status": self.status, "item": f"the exact check raised {self.error}", "error": self.error}


def _certify(P, data, y):
    if not hasattr(P, "certify"):
        return None
    try:
        return P.certify(data, y, TOL)
    except Exception as e:                                          # noqa: BLE001 - never a crash of the collection of results
        return _Failed(e)


def _above(L: float, ref: Fraction) -> bool:
    """L > ref + TOL * max(1, |ref|), exactly (L infinite: above any ref, NaN: no)."""
    if not math.isfinite(L):
        return L > 0
    return Fraction(L) > ref + Fraction(TOL) * max(1, abs(ref))


def verify(rep: dict, y, data, P, notes=None) -> list:
    bad = []
    expect = P.fingerprint(data)
    if any(v != expect for v in (rep.get("fingerprint") or {}).values()) or not rep.get("fingerprint"):
        bad.append("problem_changed")
    prot = rep.get("protocol") or {}
    if prot.get("differences_after_solve") or (prot.get("numerics") or {}).get("feastol") != TOL:
        bad.append("protocol_changed")
    scip = rep.get("scip") or {}
    z, L = scip.get("primal"), scip.get("dual")
    if z is not None and not (isinstance(z, (int, float)) and math.isfinite(z)):
        bad.append("incumbent_objective")                           # a primal bound that is not a number is no value to compare
        z = None
    if not isinstance(L, (int, float)):
        L = None
    if scip.get("status") == "infeasible":
        L = math.inf                                                # a claim that no solution exists
    zx = None                                   # the incumbent's objective, a Fraction: the exact one where the type certifies
    if z is not None:
        if y is None or not P.feasible(data, y, TOL):
            bad.append("incumbent_infeasible")
        else:
            cert = _certify(P, data, y)                             # exact re-check of what the float test accepted
            if cert is not None and notes is not None:
                notes["certify"] = cert.to_dict()
            if cert is not None and cert.status != "certified":
                bad.append("incumbent_outside_feas" if cert.status == "outside" else "incumbent_unverified")
            else:
                value = cert.objective if cert is not None else Fraction(P.objective(data, y))
                z_exact = Fraction(z)
                if abs(value - z_exact) > Fraction(TOL) * max(1, abs(z_exact)):
                    bad.append("incumbent_objective")
                else:
                    zx = value
                    if cert is not None and notes is not None:
                        primal = cert.primal
                        if primal is not None:
                            notes["primal"] = primal                 # what the record reports: the exact objective rounded UP
    if L is not None and zx is not None and _above(L, zx):
        bad.append("bound_above_incumbent")
    refs = REFERENCES.get(P.NAME, ())
    ref = reference_min(refs, rep.get("instance", ""), data.sense) if refs else None
    if ref is not None:
        att, prov = ref
        if L is not None and att is not None and L > att + TOL * _rel(att):
            bad.append("bound_above_reference")
        if zx is not None and prov is not None:
            prov_exact = Fraction(prov)
            if zx < prov_exact - Fraction(TOL) * max(1, abs(prov_exact)):
                bad.append("incumbent_below_reference")
    return bad
