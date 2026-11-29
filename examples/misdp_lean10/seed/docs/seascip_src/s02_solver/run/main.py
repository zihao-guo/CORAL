"""Solve one instance with one program (the subprocess entry; docs/SOLVER.md).

  python -u program.py --instance-dir D --output sol.json          (prefix added by launch.sandbox)
         --problem TYPE --instance P [--sha256 H] [--program candidate.py] --time-limit T [--r-rep R] [--seed-shift S]

Order: read the instance -> model with the protocol parameters, the variables, objective and rows, the type's handlers and the
trajectory handler -> load the program and call ``register(model, inst, rt)`` -> post-checks (still PROBLEM stage, problem
unchanged, protocol parameters re-applied, no program plugin named ``sea_*``) -> limits/time = T - reserve - setup -> optimize ->
report.  Without ``--program`` (or ``--program none``) the run is stock SCIP with the type's legality check: the baseline.
``--no-handlers`` (no program allowed) leaves out the type's handlers: stock SCIP on the rest of the problem, the research stage's
ablation reference (``scripts/run_ablation.py``); its report has mode ``no_handlers`` and is never scored or verified as a result.
The problem type (``instance/<type>.py``) is the only place that knows the instance format; ``--problem`` names it.

A Python exception inside any callback is fatal for the instance: SCIP aborts the solve and the first exception (with its
traceback, from ``sys.unraisablehook``) is the failure.  Time: SCIP's own limits/time = T - reserve - setup; the parent kills
the process group at T + grace (a scored timeout).

Writes in the work directory: report.json, sol.json (the incumbent y or {"feasible": false}), bounds.jsonl, scip.log,
scip_stats.json, candidate_output.txt.  ``primal`` and ``dual`` of the report are in minimisation space.
"""
from __future__ import annotations

import os

from s02_solver import THREAD_VARS

for _v in THREAD_VARS:
    os.environ[_v] = "1"                                  # one core per run; before numpy loads its BLAS

import argparse                                           # noqa: E402
import json                                               # noqa: E402
import sys                                                # noqa: E402
import traceback                                          # noqa: E402

import numpy as np                                        # noqa: E402

from s02_solver.run import clock                         # noqa: E402

SCHEMA = "seascip.v4.report/1"


class Failure(Exception):
    def __init__(self, cls: str, message: str, tb: str = ""):
        super().__init__(message)
        self.cls, self.message, self.tb = cls, message, tb


def _write_json(path: str, obj) -> None:
    with open(path + ".tmp", "w") as f:
        json.dump(obj, f)
    os.replace(path + ".tmp", path)


def _finite(x):
    return float(x) if x is not None and np.isfinite(x) and abs(x) < 1e19 else None     # 1e19: an infinity guard


def run(a, out_dir: str, unraisable: list) -> dict:
    from pyscipopt import Model, SCIP_STAGE
    from common.taskspec import file_sha256
    from s02_solver import instance
    from s02_solver.report import stats, trajectory
    from s02_solver.run import capi, program, protocol
    from s02_solver.run.services import Services

    T, r_rep, seed = float(a.time_limit), float(a.r_rep), int(a.seed_shift)
    sha = file_sha256(a.instance)
    if a.sha256 and sha != a.sha256:
        raise Failure("runtime_error", f"instance sha256 mismatch: expected {a.sha256[:12]}, found {sha[:12]}")
    P = instance.get(a.problem)
    data = P.read(a.instance)
    family = os.path.basename(os.path.dirname(os.path.abspath(a.instance)))
    model = Model()
    model.hideOutput()
    model.setLogfile(os.path.join(out_dir, "scip.log"))
    protocol.apply(model, seed, P.SETTINGS)
    inst = P.build(model, data)
    has_program = a.program not in (None, "", "none", "None")
    if a.no_handlers and has_program:
        raise Failure("runtime_error", "--no-handlers runs stock SCIP only: no program")
    feastol = model.getParam("numerics/feastol")
    att = P.attach(model, inst, feastol, program.runtime_spawn, legality=not a.no_handlers)
    traj = trajectory.attach(model, os.path.join(out_dir, "bounds.jsonl"))
    rt = Services(inst, T, feastol, att.services)
    want = protocol.expected(model, P.SETTINGS)
    fp = {"built": P.fingerprint_model(model, inst)}
    scip = capi.scip_ptr(model)
    runtime_plugins = capi.plugin_names(scip)
    rep = {"schema": SCHEMA, "instance": f"{family}__{os.path.splitext(os.path.basename(a.instance))[0]}", "family": family,
           "sha256": sha, "sense": data.sense, "T": T, "r_rep": r_rep, "seed_shift": seed,
           "mode": "no_handlers" if a.no_handlers else ("program" if has_program else "empty"), "status": "ok",
           "failure_class": None, "message": "", "traceback": "", "fingerprint": fp, "protocol": {}, "program_plugins": {}}

    # ---- the program
    if has_program:
        code = open(a.program, encoding="utf-8").read()
        cls, msg = program.static_check(code)
        if cls:
            raise Failure(cls, msg)
        program.install_guard(a.program, a.instance, out_dir)
        try:
            mod = program.load(code, a.program)
        except BaseException as e:                                  # noqa: BLE001
            raise Failure("import_error", f"{type(e).__name__}: {e}", traceback.format_exc()[-3000:])
        why = program.lint(mod)
        if why:
            raise Failure("lint", why)
        try:
            mod.register(model, inst, rt)
        except BaseException as e:                                  # noqa: BLE001
            raise Failure("register_exception", f"{type(e).__name__}: {e}", traceback.format_exc()[-3000:])
        if model.getStage() != SCIP_STAGE.PROBLEM:
            raise Failure("protocol", "register() left the PROBLEM stage (it must only add plugins, parameters, constraints)")
        fp["registered"] = P.fingerprint_model(model, inst)
        if fp["registered"] != fp["built"]:
            raise Failure("protocol", "register() changed the problem (a variable's type, bounds or objective, the objective, "
                                      "or a row of the instance)")
        added = {k: [n for n in v if n not in runtime_plugins[k]] for k, v in capi.plugin_names(scip).items()}
        rep["program_plugins"] = {k: v for k, v in added.items() if v}
        bad = [n for v in added.values() for n in v if n.startswith("sea_")]
        if bad:
            raise Failure("protocol", f"plugin names starting with sea_ are reserved for the runtime: {bad}")
        overridden = sorted(protocol.differences(model, want))
        for k in overridden:
            model.setParam(k, want[k])
        rep["protocol"]["overridden_at_register"] = overridden

    # ---- solve
    left = T - r_rep - clock.elapsed()
    model.setParam("limits/time", float(max(left, 0.5)))
    want["limits/time"] = model.getParam("limits/time")
    rep["timing"] = {"setup_seconds": clock.elapsed()}
    error = None
    try:
        model.optimize()
    except BaseException as e:                                      # noqa: BLE001
        error = e
    rep["timing"]["solve_end"] = clock.elapsed()
    att.close()
    if unraisable or error is not None:
        first = unraisable[0] if unraisable else (type(error).__name__, str(error), "")
        raise Failure("callback_exception", f"{first[0]}: {first[1]}", first[2])

    # ---- report
    sol = model.getBestSol() if model.getNSols() > 0 else None
    y = None if sol is None else [float(model.getSolVal(sol, v)) for v in inst.y]
    traj.finalize()
    maximize = model.getObjectiveSense() == "maximize"            # the report is in minimisation space

    def min_space(x):
        return -x if (maximize and x is not None) else x

    rep["scip"] = {"status": model.getStatus(), "nodes": int(model.getNNodes()), "lp_iterations": int(model.getNLPIterations()),
                   "solving_time": float(model.getSolvingTime()),
                   "primal": min_space(_finite(model.getPrimalbound())) if sol else None,
                   "dual": min_space(_finite(model.getDualbound())),
                   "version": f"{model.getMajorVersion()}.{model.getMinorVersion()}.{model.getTechVersion()}"}
    fp["solved"] = P.fingerprint_model(model, inst)
    rep["protocol"]["differences_after_solve"] = {k: list(v) for k, v in protocol.differences(model, want).items()}
    rep["protocol"]["numerics"] = {k: model.getParam(f"numerics/{k}") for k in ("epsilon", "feastol", "infinity")}
    rep["plugins"] = stats.plugin_stats(model, os.path.join(out_dir, "scip_stats.json"), rep["program_plugins"], att.handlers)
    rep.update(att.report())
    rep["timing"]["peak_wall"] = clock.elapsed()
    _write_json(a.output, {"y": y} if y is not None else {"feasible": False})
    return rep


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--problem", required=True)
    ap.add_argument("--instance", required=True)
    ap.add_argument("--sha256", default="")
    ap.add_argument("--program", default="none")
    ap.add_argument("--output", required=True)
    ap.add_argument("--time-limit", type=float, default=120.0)
    ap.add_argument("--r-rep", type=float, default=5.0)
    ap.add_argument("--seed-shift", type=int, default=0)
    ap.add_argument("--no-handlers", action="store_true")
    ap.add_argument("--instance-dir", default=None)              # appended by launch.sandbox; unused
    a = ap.parse_args(argv)
    sys.argv = sys.argv[:1]                                     # the command line names the instance file: not for programs
    clock.init()
    out_dir = os.path.dirname(os.path.abspath(a.output))
    os.makedirs(out_dir, exist_ok=True)
    log = open(os.path.join(out_dir, "candidate_output.txt"), "w", buffering=1)
    sys.stdout = sys.stderr = log
    unraisable = []

    def hook(u):
        tb = "".join(traceback.format_exception(type(u.exc_value), u.exc_value, u.exc_traceback))
        unraisable.append((type(u.exc_value).__name__, str(u.exc_value), tb[-3000:]))
        log.write(tb)
    sys.unraisablehook = hook
    code = 0
    try:
        rep = run(a, out_dir, unraisable)
    except BaseException as e:                                      # noqa: BLE001
        f = e if isinstance(e, Failure) else Failure("runtime_error", f"{type(e).__name__}: {e}", traceback.format_exc()[-3000:])
        log.write(f"{f.cls}: {f.message}\n{f.tb}\n")
        rep = {"schema": SCHEMA, "status": "failed", "failure_class": f.cls, "message": f.message[:2000], "traceback": f.tb,
               "timing": {"peak_wall": clock.elapsed()}}
        code = 3
    _write_json(os.path.join(out_dir, "report.json"), rep)
    log.flush()
    os._exit(code)


if __name__ == "__main__":
    main()
