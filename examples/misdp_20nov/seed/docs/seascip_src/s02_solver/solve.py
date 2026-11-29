"""Solve one instance with one program (the subprocess that ``launch.py`` starts).

  python -u program.py --instance-dir D --output sol.json          (prefix added by ``launch.run_program``)
         --problem TYPE --instance P [--sha256 H] [--program candidate.py] --time-limit T [--r-rep R] [--seed-shift S]

Order: model with the protocol parameters -> the program (static test, guard, load, lint) -> ``sea_plugin.include`` and the trajectory handler
-> read the instance: the plugin's reader builds the model (variables, objective, rows, the type's handlers) and calls ``register(model, inst, rt)``,
exactly what a user's ``model.readProblem`` does -> post-checks (still PROBLEM stage, problem unchanged, protocol parameters re-applied, no program
plugin named ``sea_*``) -> limits/time = T - reserve - setup -> optimize -> report.  Without ``--program`` (or ``--program none``) the run is stock
SCIP with the type's legality check: the baseline.
``--no-handlers`` (no program allowed) leaves out the type's handlers: stock SCIP on the rest of the problem, the research stage's
ablation reference (``scripts/run_ablation.py``); its report has mode ``no_handlers`` and is never scored or verified as a result.
The problem type (``sea_plugin``) is the only place that knows the instance format; ``--problem`` names it.

A Python exception inside any callback is fatal for the instance: SCIP aborts the solve and the first exception (with its
traceback, from ``sys.unraisablehook``) is the failure.  Time: SCIP's own limits/time = T - reserve - setup; the parent kills
the process group at T + grace (a scored timeout).

Writes in the work directory: report.json, sol.json (the incumbent y or {"feasible": false}), bounds.jsonl, scip.log,
scip_stats.json, candidate_output.txt.  ``primal`` and ``dual`` of the report are in minimisation space.

Two small helpers of the subprocess live here, above ``run``:
  the run clock            ``elapsed()``: seconds since the parent launched the process, on CLOCK_MONOTONIC.  ``SEASCIP_T0`` carries the parent's
                           ``time.monotonic()`` value read immediately before ``Popen``; without it (a manual run) the origin is the import time.
  the plugin statistics    ``plugin_stats``: calls and time of every plugin the program added, and of the runtime's own constraint handlers,
                           from SCIP's statistics file (``writeStatisticsJson``); the full JSON stays in the work directory.
The bounds trajectory (``bounds.jsonl``) is ``bound_trajectory.py``.

Import rules of this process: it imports nothing of ``common``, ``launch``, ``verify_result`` and ``normalize_result``, and nothing of ``sea_plugin``, numpy or pyscipopt
until ``run``: the run clock starts at the import, and ``run`` (after the arguments are parsed and the handler that writes the failure report is in place) sets the thread
variables first, then loads pyscipopt (with numpy), ``sea_plugin`` and ``bound_trajectory`` (whose handler derives from a pyscipopt class): a pyscipopt that cannot be imported
is a ``runtime_error`` report, not a bare traceback.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import traceback

try:                                                      # the run clock starts here, before ``run`` loads pyscipopt
    ORIGIN = float(os.environ["SEASCIP_T0"])
except (KeyError, ValueError):                 # missing or not a number: the import time
    ORIGIN = time.monotonic()


def elapsed() -> float:
    return time.monotonic() - ORIGIN


class Failure(Exception):
    def __init__(self, cls: str, message: str, tb: str = ""):
        super().__init__(message)
        self.cls, self.tb = cls, tb


def _write_json(path: str, obj) -> None:                      # what ``common.files.atomic_write(path)`` does, written out: the child imports nothing of ``common``
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(obj, f)
    os.replace(tmp, path)


# kind (``libscip.PLUGIN_KINDS``) -> (statistics section, sub-key holding the plugins, calls field, time field)
SECTIONS = {"Heur": ("heuristics", "plugins", "calls", "time"), "Sepa": ("separator", "plugins", "calls", "exec_time"),
            "Prop": ("propagator", "plugins", "calls", "total_time"), "Branchrule": ("branchrules", "plugins", None, "time"),
            "Relax": ("relaxator", "relaxators", "calls", "time"), "Conshdlr": ("constraint", "plugins", None, None)}


def plugin_stats(model, path: str, program_plugins: dict, handlers: tuple) -> list:
    """[{name, type, calls, time_s}] for the program's plugins and the runtime's ``handlers``; [] when SCIP cannot write its statistics."""
    try:
        model.writeStatisticsJson(path)
        with open(path) as f:
            st = json.load(f)
    except Exception:                                              # noqa: BLE001  statistics are diagnostics only
        return []
    want = {(k, n) for k, names in program_plugins.items() for n in names} | {("Conshdlr", n) for n in handlers}
    out = []
    for kind, name in sorted(want):
        if kind not in SECTIONS:
            out.append({"name": name, "type": kind, "calls": None, "time_s": None})
            continue
        sec, sub, calls_key, time_key = SECTIONS[kind]
        d = ((st.get(sec) or {}).get(sub) or {}).get(name) or {}
        if kind == "Conshdlr":
            calls = sum(int(d.get(f) or 0) for f in ("separation_calls", "propagation_calls", "enforcement_lp_calls",
                                                       "enforcement_relax_calls", "enforcement_ps_calls", "check_calls"))
            time_s = ((st.get("constiming") or {}).get("plugins") or {}).get(name, {}).get("total_time")
        else:
            time_s = d.get(time_key)
            calls = sum(int(d.get(f) or 0) for f in ("nlpcalls", "nexterncalls", "npscalls")) if kind == "Branchrule" else d.get(calls_key)
        out.append({"name": name, "type": kind, "calls": calls, "time_s": time_s})
    return out


class _Registration:
    """What ``run`` hands to ``sea_plugin.include`` as the program: right before the program's ``register`` it takes the snapshots that the
    post-checks compare with (the problem as built, the plugins that are there), then calls the program and keeps its own exception apart from
    the plugin's failures.  Without a program it only takes the snapshots."""

    def __init__(self, mod):
        self.mod = mod
        self.error = None
        self.built = self.plugins = self.want = None

    def register(self, model, inst, rt):
        from s02_solver import scip_protocol
        from sea_plugin import libscip
        self.built = self.plugin.P.fingerprint_model(model, inst, self.plugin.att)
        self.plugins = libscip.plugin_names(libscip.scip_ptr(model))
        self.want = scip_protocol.expected(model, self.plugin.P.SETTINGS)         # the handler's parameters exist now: the protocol as it stands before the program
        if self.mod is None:
            return
        try:
            self.mod.register(model, inst, rt)
        except BaseException as e:                                  # noqa: BLE001
            self.error = (f"{type(e).__name__}: {e}", traceback.format_exc()[-3000:])
            raise
        self.overridden = sorted(scip_protocol.differences(model, self.want))
        for k in self.overridden:                                   # reset HERE: SCIP acts on parameters when the reader returns (a variable permutation)
            model.setParam(k, self.want[k])


def run(a, out_dir: str, unraisable: list) -> dict:
    import sea_plugin
    for var in sea_plugin.THREAD_VARS:
        os.environ[var] = "1"                                       # one core per run; before numpy loads its BLAS
    from pyscipopt import Model, SCIP_STAGE
    from s02_solver import program_guard, scip_protocol, bound_trajectory
    from sea_plugin import libscip, plugin as plugin_mod, problem_types

    T, r_rep, seed = a.time_limit, a.r_rep, a.seed_shift
    P = problem_types.get(a.problem)
    family = os.path.basename(os.path.dirname(os.path.abspath(a.instance)))
    model = Model()
    model.hideOutput()
    model.setLogfile(os.path.join(out_dir, "scip.log"))
    scip_protocol.apply(model, seed, P.SETTINGS)
    has_program = a.program not in (None, "", "none", "None")
    if a.no_handlers and has_program:
        raise Failure("runtime_error", "--no-handlers runs stock SCIP only: no program")
    mod = None
    if has_program:                                                 # the program: static test, guard, load, lint
        code = open(a.program, encoding="utf-8").read()
        cls, msg = program_guard.static_check(code)
        if cls:
            raise Failure(cls, msg)
        readable = [os.path.dirname(os.path.abspath(sea_plugin.__file__)), os.environ.get(plugin_mod.LEAN_ENV, "")] + os.environ.get(sea_plugin.LEAN_READ_ENV, "").split(os.pathsep)     # what the plugin reads for a program: itself (the kernel id hashes its sources), the frozen individual, the Lean project
        program_guard.install_guard(a.program, a.instance, out_dir, readable)
        try:
            mod = program_guard.load(code, a.program)
        except BaseException as e:                                  # noqa: BLE001
            raise Failure("import_error", f"{type(e).__name__}: {e}", traceback.format_exc()[-3000:])
        why = program_guard.lint(mod)
        if why:
            raise Failure("lint", why)
    reg = _Registration(mod)
    plugin = sea_plugin.include(model, reg, problem=a.problem, spawn=program_guard.runtime_spawn, legality=not a.no_handlers)
    model.setParam("limits/time", T)                                # what the program sees while it registers: ``rt.T`` and ``limits/time`` are T
    plugin.time_limit = T
    plugin.expect_sha256 = a.sha256                         # the identity of an instance is the hash of the bytes the READER parsed (one open of the path)
    reg.plugin = plugin
    traj = bound_trajectory.attach(model, os.path.join(out_dir, "bounds.jsonl"), elapsed)
    try:                                                            # what a user does: read the instance (reader -> build -> register)
        plugin.read(a.instance)
    except problem_types.InstanceMismatch as e:                           # other bytes than the expected ones: nothing was built, no program ran
        raise Failure("runtime_error", str(e))
    except BaseException as e:                                      # noqa: BLE001
        if reg.error:
            raise Failure("register_exception", *reg.error)
        first = unraisable[0] if unraisable else (type(e).__name__, str(e), "")
        raise Failure("runtime_error", f"{first[0]}: {first[1]}", first[2] or traceback.format_exc()[-3000:])
    data, inst, att = plugin.data, plugin.inst, plugin.att
    fp = {"built": reg.built}
    want = reg.want
    scip = libscip.scip_ptr(model)
    runtime_plugins = reg.plugins
    rep = {"instance": f"{family}__{os.path.splitext(os.path.basename(a.instance))[0]}", "family": family,
           "sha256": plugin.sha256, "sense": data.sense, "T": T, "r_rep": r_rep, "seed_shift": seed,
           "mode": "no_handlers" if a.no_handlers else ("program" if has_program else "empty"), "status": "ok",
           "failure_class": None, "message": "", "traceback": "", "fingerprint": fp, "protocol": {}, "program_plugins": {}}

    # ---- the program, after its register
    if has_program:
        if model.getStage() != SCIP_STAGE.PROBLEM:
            raise Failure("protocol", "register() left the PROBLEM stage (it must only add plugins, parameters, constraints)")
        fp["registered"] = P.fingerprint_model(model, inst, att)
        if fp["registered"] != fp["built"]:
            raise Failure("protocol", "register() changed the problem (a variable's type, bounds or objective, the objective, "
                                      "or a row of the instance)")
        added = ((k, [n for n in v if n not in runtime_plugins[k]]) for k, v in libscip.plugin_names(scip).items())
        rep["program_plugins"] = {k: v for k, v in added if v}
        bad = [n for v in rep["program_plugins"].values() for n in v if n.startswith("sea_")]
        if bad:
            raise Failure("protocol", f"plugin names starting with sea_ are reserved for the runtime: {bad}")
        rep["protocol"]["overridden_at_register"] = reg.overridden

    # ---- solve
    left = T - r_rep - elapsed()
    model.setParam("limits/time", max(left, 0.5))
    want["limits/time"] = model.getParam("limits/time")
    rep["timing"] = {"setup_seconds": elapsed()}
    error = None
    try:
        model.optimize()
    except BaseException as e:                                      # noqa: BLE001
        error = e
    rep["timing"]["solve_end"] = elapsed()
    plugin.close()
    if unraisable or error is not None:
        first = unraisable[0] if unraisable else (type(error).__name__, str(error), "")
        raise Failure("callback_exception", f"{first[0]}: {first[1]}", first[2])

    # ---- report
    sol = model.getBestSol()
    y = None if sol is None else [model.getSolVal(sol, v) for v in inst.y]
    traj.finalize()
    maximize = model.getObjectiveSense() == "maximize"            # the report is in minimisation space

    def reported(x):                                                # SCIP's infinity is no value
        if not scip_protocol.reportable(x):
            return None
        return -x if maximize else x

    rep["scip"] = {"status": model.getStatus(), "nodes": model.getNNodes(), "lp_iterations": model.getNLPIterations(),
                   "solving_time": model.getSolvingTime(),
                   "primal": reported(model.getPrimalbound()) if sol else None,
                   "dual": reported(model.getDualbound()),
                   "version": libscip.version(model)}
    fp["solved"] = P.fingerprint_model(model, inst, att)
    rep["protocol"]["differences_after_solve"] = scip_protocol.differences(model, want)
    rep["protocol"]["numerics"] = {k: model.getParam(f"numerics/{k}") for k in ("epsilon", "feastol", "infinity")}
    rep["plugins"] = plugin_stats(model, os.path.join(out_dir, "scip_stats.json"), rep["program_plugins"], att.handlers)
    rep.update(plugin.report())
    rep["timing"]["peak_wall"] = elapsed()
    _write_json(a.output, {"y": y} if y is not None else {"feasible": False})
    return rep


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--problem", required=True)
    ap.add_argument("--instance", required=True)
    ap.add_argument("--sha256")
    ap.add_argument("--program")
    ap.add_argument("--output", required=True)
    ap.add_argument("--time-limit", type=float, default=120.0)
    ap.add_argument("--r-rep", type=float, default=5.0)
    ap.add_argument("--seed-shift", type=int, default=0)
    ap.add_argument("--no-handlers", action="store_true")
    ap.add_argument("--instance-dir",
                    help="the directory of the instance file; ``launch.run_program`` puts it into the command line and this process never reads it: it shows in the process list, "
                         "where the solver processes are found by `program.py --instance-dir`")
    a = ap.parse_args(argv)
    sys.argv = sys.argv[:1]                                     # the command line names the instance file: not for programs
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
        log.write(f"{f.cls}: {f}\n{f.tb}\n")
        rep = {"status": "failed", "failure_class": f.cls, "message": str(f)[:2000], "traceback": f.tb,
               "timing": {"peak_wall": elapsed()}}
        code = 3
    _write_json(os.path.join(out_dir, "report.json"), rep)
    log.flush()
    os._exit(code)


if __name__ == "__main__":
    main()
