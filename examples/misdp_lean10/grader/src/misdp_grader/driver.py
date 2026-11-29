"""Evaluate one SEA-SCIP program on a split of the MISDP data with SEA-SCIP's own evaluator (branch 20Nov_lean).

Runs inside the `evoscip` conda environment (SCIP 10.0.3 + PySCIPOpt 6.1.0), NOT in the CORAL grader venv.
The scoring is SEA-SCIP's unchanged `gap-lex-v1` fitness (s03_evolve/fitness.py): n_finite = instances with a finite
uncapped SCIP gap, m = mean log(1 + g) over them, F = (n_finite - 1 + 1/(1 + m)) / n (0 if n_finite = 0). The solver
protocol (tolerances, one thread, pinned parameters, parent-side verification) is SEA-SCIP's, unmodified.

The data root defaults to the SEA-SCIP checkout's cfg (data.root); give --data-root to evaluate on another tree
(the training checkout has no test split; for the 10-instance task the full tree is data_10_5X2).

usage: python driver.py --seascip ROOT --program FILE --split {pilot_train,val,test} --time-limit T
                        --cores 44-63 --workdir DIR --out result.json [--data-root DIR]
"""
import argparse
import json
import os
import sys


def parse_cores(s):
    out = []
    for part in s.split(","):
        a, _, b = part.partition("-")
        out.extend(range(int(a), int(b or a) + 1))
    return out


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
    a = ap.parse_args()

    src = os.path.join(os.path.abspath(a.seascip), "src")
    sys.path.insert(0, src)
    from common import paths
    from common.config import RunConfig, load_data_root
    from common.core_models import Plan
    from evaluate.rows import aggregate_rows, failure_row, instance_row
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

    ev = evaluator.evaluate(code, Plan("coral", 0, 0, []), a.split, cfg, os.path.abspath(a.workdir), len(cores),
                            instances=insts, N=len(insts))
    rows = []
    for item in ev.instances:
        try:
            rows.append(instance_row(item, a.time_limit))
        except Exception as e:  # keep the report even if one row cannot be read
            rows.append(failure_row(getattr(item, "instance", "?"), "row_error", repr(e)))
    agg = aggregate_rows(rows, [n for n, _ in insts]) if rows else {}
    out = {"ok": bool(ev.ok), "split": a.split, "time_limit": a.time_limit, "n_instances": len(insts),
           "fitness_version": fitness.FITNESS_VERSION, "data_root": root,
           "F": ev.F, "n_finite": ev.n_finite, "mean_log_gap": ev.mean_log_gap, "geo_gap": ev.geo_gap,
           "n_opt": ev.n_opt, "n_feasible": ev.n_feasible,
           "failure_class": ev.failure_class, "error_message": ev.error_message, "failure_item": ev.failure_item,
           "aggregate": agg, "rows": rows}
    with open(a.out, "w") as f:
        json.dump(out, f, indent=1, default=str)
    print(json.dumps({k: out[k] for k in ("ok", "F", "n_finite", "geo_gap", "n_opt", "n_feasible", "failure_class")}))


if __name__ == "__main__":
    main()
