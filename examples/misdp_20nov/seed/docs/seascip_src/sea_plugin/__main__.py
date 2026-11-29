"""``python -m sea_plugin INSTANCE.cbf [--program program.py] [--time S] [--seed N]``: solve one instance with the plugins of a program.

What a user does with three lines (``Model()``, ``sea_plugin.include``, ``readProblem``, ``optimize``), plus the parameters a run of the
evaluation fixes and the user chooses: one thread, the wall clock (the node SDP runs in a helper process), ``limits/time`` and the seed.
Prints one JSON line: status, primal and dual bound (minimisation space), nodes, LP iterations, the solving time, a hash of the incumbent and
the framework modules that are loaded (there must be none).  ``--out FILE`` keeps the incumbent as ``{"y": [...]}``.
"""
from __future__ import annotations

import os

from sea_plugin import FRAMEWORK, THREAD_VARS

for _v in THREAD_VARS:
    os.environ.setdefault(_v, "1")                      # one thread: before numpy loads its BLAS

import argparse                                         # noqa: E402
import hashlib                                          # noqa: E402
import json                                             # noqa: E402
import struct                                           # noqa: E402
import sys                                              # noqa: E402


def incumbent_hash(y) -> str:
    return hashlib.sha256(b"".join(struct.pack("<d", v) for v in y)).hexdigest()[:16]


def main(argv=None, *, program=None, lean=None) -> int:
    ap = argparse.ArgumentParser(prog="sea_plugin", description=__doc__.split("\n")[0])
    ap.add_argument("instance")
    ap.add_argument("--program", default=program, help="a Python file with register(model, inst, rt) (default: none, the handler only)")
    ap.add_argument("--lean", default=lean, help="the directory of a frozen Lean individual (default: $SEA_LEAN_INDIVIDUAL)")
    ap.add_argument("--time", type=float, help="SCIP's limits/time in seconds (default: none)")
    ap.add_argument("--seed", type=int, default=0, help="randomization/randomseedshift")
    ap.add_argument("--threads", type=int, default=1)
    ap.add_argument("--out", help="write the incumbent as JSON {\"y\": [...]}")
    a = ap.parse_args(argv)
    from pyscipopt import Model
    import sea_plugin
    model = Model()
    model.hideOutput()
    plugin = sea_plugin.include(model, a.program, lean=a.lean)
    for name, value in (("parallel/maxnthreads", a.threads), ("lp/threads", a.threads), ("timing/clocktype", 2),
                        ("randomization/randomseedshift", a.seed)):
        model.setParam(name, value)
    if a.time is not None:
        model.setParam("limits/time", a.time)
    model.readProblem(a.instance)
    model.optimize()
    sol = model.getBestSol()
    y = None if sol is None else [model.getSolVal(sol, v) for v in plugin.inst.y]
    sign = -1 if model.getObjectiveSense() == "maximize" else 1
    out = {"status": model.getStatus(), "nodes": model.getNNodes(), "lp_iterations": model.getNLPIterations(),
           "primal": sign * model.getPrimalbound() if sol else None,
           "dual": sign * model.getDualbound(), "solving_time": round(model.getSolvingTime(), 3),
           "incumbent": None if y is None else incumbent_hash(y),
           "framework_modules": sorted({m.split(".")[0] for m in sys.modules} & set(FRAMEWORK)), "lean": plugin.lean_report()}
    if a.out and y is not None:
        with open(a.out, "w", encoding="utf-8") as f:
            json.dump({"y": y}, f)
    print(json.dumps(out), flush=True)
    plugin.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
