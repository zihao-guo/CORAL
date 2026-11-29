"""Evaluate one SEA-SCIP program on a split of the MISDP data with SEA-SCIP's own evaluator (branch 20Nov_lean).

Runs inside the `evoscip101` conda environment (SCIP 10.1.0 + SoPlex 8.1.0 + PySCIPOpt 6.1.0), NOT in the CORAL grader
venv. The evaluation is SEA-SCIP's, unmodified: `s03_evolve.ub.evaluator.evaluate` runs every instance through
`s02_solver.solve`, which loads the program with `sea_plugin.include(model, program)` (the program is a plugin of a stock
SCIP), verifies the result in the parent and scores it with `gap-lex-v1` (s03_evolve/fitness.py): n_finite = instances with
a finite uncapped SCIP gap, m = mean log(1 + g) over them, F = (n_finite - 1 + 1/(1 + m)) / n (0 if n_finite = 0).

After a successful evaluation, `--standalone INSTANCE` additionally checks that the program works as a plugin WITHOUT the
framework: a clean `python -I -m sea_plugin INSTANCE --program program.py` whose sys.path holds only a copy of
`src/sea_plugin` and the program must finish and load no framework module (the check of scripts/check_standalone.py,
without its bit-for-bit comparison against the harness run).

usage: python driver.py --seascip ROOT --program FILE --split {pilot_train,train,test} --time-limit T
                        --cores 44-63 --workdir DIR --out result.json [--data-root DIR] [--standalone NAME --standalone-time S]
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import time


def parse_cores(s):
    out = []
    for part in s.split(","):
        a, _, b = part.partition("-")
        out.extend(range(int(a), int(b or a) + 1))
    return out


def standalone_check(src: str, program: str, cbf: str, T: float, core: int, wd: str) -> dict:
    """``python -I -m sea_plugin`` on a copy of the plugin and the program, in an otherwise empty directory."""
    if os.path.isdir(wd):
        shutil.rmtree(wd)
    os.makedirs(wd)
    shutil.copytree(os.path.join(src, "sea_plugin"), os.path.join(wd, "sea_plugin"),
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    shutil.copy(program, os.path.join(wd, "program.py"))
    boot = ("import sys; sys.path[:0] = [%r]; import runpy; "
            "sys.argv = ['sea_plugin'] + sys.argv[1:]; runpy.run_module('sea_plugin', run_name='__main__')" % wd)
    argv = ["taskset", "-c", str(core), sys.executable, "-I", "-c", boot, cbf, "--program", os.path.join(wd, "program.py"),
            "--time", f"{T:g}"]
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "PYTHONHOME")}
    env.update(OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1", MKL_NUM_THREADS="1", NUMEXPR_NUM_THREADS="1")
    t0 = time.time()
    try:
        p = subprocess.run(argv, cwd=wd, env=env, capture_output=True, text=True, timeout=T + 120)
    except subprocess.TimeoutExpired:
        return {"ok": False, "why": f"standalone run did not finish within {T + 120:g} s"}
    out = {"returncode": p.returncode, "wall": round(time.time() - t0, 1), "stderr_tail": p.stderr[-3000:]}
    line = next((l for l in reversed(p.stdout.strip().splitlines()) if l.startswith("{")), None)
    if p.returncode != 0 or line is None:
        return {**out, "ok": False, "why": f"standalone run exited {p.returncode} without a result line"}
    res = json.loads(line)
    out["result"] = res
    if res.get("framework_modules"):
        return {**out, "ok": False, "why": f"framework modules loaded: {res['framework_modules']}"}
    return {**out, "ok": True, "why": ""}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seascip", required=True)
    ap.add_argument("--program", required=True)
    ap.add_argument("--split", required=True)
    ap.add_argument("--time-limit", type=float, required=True)
    ap.add_argument("--cores", required=True)
    ap.add_argument("--workdir", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--data-root", default=None)
    ap.add_argument("--limit", type=int, default=0, help="only the first N instances of the split (debugging)")
    ap.add_argument("--standalone", default=None, help="instance stem for the standalone plugin check (none: skip)")
    ap.add_argument("--standalone-time", type=float, default=30.0)
    a = ap.parse_args()

    src = os.path.join(os.path.abspath(a.seascip), "src")
    sys.path.insert(0, src)
    from common import paths
    from common.run_config import RunConfig, load_data_root
    from evaluate.result_rows import aggregate_rows, failure_row, instance_row
    from s03_evolve import fitness
    from s03_evolve.ub import evaluator

    cores = parse_cores(a.cores)
    root = os.path.abspath(a.data_root) if a.data_root else load_data_root()
    cfg = RunConfig().with_overrides(time_limit=a.time_limit, cores=cores,
                                     workers={"train": len(cores), "test": len(cores)},
                                     seascip={"runtime": {"data_root": root}})
    insts = paths.misdp_instance_dirs(a.split, root)
    if a.limit:
        insts = insts[: a.limit]
    with open(a.program) as f:
        code = f.read()

    ev = evaluator.evaluate(code, a.split, cfg, os.path.abspath(a.workdir), len(cores), instances=insts)
    rows = []
    for item in ev.instances:
        try:
            rows.append(instance_row(item))
        except Exception as e:  # keep the report even if one row cannot be read
            rows.append(failure_row(getattr(item, "instance", "?"), "row_error", repr(e)))
    agg = aggregate_rows(rows, [n for n, _ in insts]) if rows else {}
    out = {"ok": bool(ev.ok), "split": a.split, "time_limit": a.time_limit, "n_instances": len(insts),
           "fitness_version": fitness.FITNESS_VERSION, "data_root": root,
           "F": ev.F, "n_finite": ev.n_finite, "mean_log_gap": ev.mean_log_gap, "geo_gap": ev.geo_gap,
           "n_opt": ev.n_opt, "n_feasible": ev.n_feasible,
           "failure_class": ev.failure_class, "error_message": ev.error_message, "failure_item": ev.failure_item,
           "aggregate": agg, "rows": rows, "standalone": None}
    if ev.ok and a.standalone:
        cbf = dict(paths.misdp_instance_dirs("train", root) + paths.misdp_instance_dirs("test", root))
        name = next(n for n in cbf if n.split("__", 1)[1] == a.standalone)
        out["standalone"] = standalone_check(src, os.path.abspath(a.program), cbf[name], a.standalone_time, cores[0],
                                             os.path.join(os.path.abspath(a.workdir), "standalone"))
    with open(a.out, "w") as f:
        json.dump(out, f, indent=1, default=str)
    print(json.dumps({k: out[k] for k in ("ok", "F", "n_finite", "geo_gap", "n_opt", "n_feasible", "failure_class")}
                     | {"standalone_ok": (out["standalone"] or {}).get("ok")}))


if __name__ == "__main__":
    main()
