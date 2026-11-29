"""MISDP grader: runs SEA-SCIP's own evaluator (branch 20Nov_lean, SCIP 10.1.0, in the `evoscip101` conda env) on the program and returns
SEA-SCIP's gap-lex-v1 scalar F = (n_finite - 1 + 1/(1 + m)) / n (larger is better; 1 = every instance closed).

The solver protocol, tolerances, verification and the fitness are SEA-SCIP's, unmodified (see driver.py).
Real eval: the `val` split (10 instances, the whole training set) at `time_limit` s each.  `coral eval --tune`: the same
10 instances (`pilot_train` = val) at `tune_time_limit` s each -- use it for most iterations.

The program must be a plugin for a stock SCIP: the evaluator loads it through `sea_plugin.include`, and after every successful
eval the driver also runs it standalone (`python -I -m sea_plugin`, only `sea_plugin` + program.py on sys.path, see
driver.py). A program that fails the standalone run scores as failed.
"""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

from coral.grader import TaskGrader

DRIVER = Path(__file__).with_name("driver.py")


def _fmt_g(r: dict) -> str:
    if r.get("g_infinite"):
        return "inf"
    g = r.get("g")
    return "-" if g is None else f"{g:.3g}"


class Grader(TaskGrader):
    def describe_tune(self) -> str:
        return (f"TUNE mode: the 10 training instances at {self.args['tune_time_limit']} s each "
                "(a few minutes). A real eval runs the same 10 instances at "
                f"{self.args['time_limit']} s each (about 10 minutes).")

    def evaluate(self):
        a = self.args
        prog = Path(self.codebase_path) / a["program_file"]
        if not prog.is_file():
            return self.fail(f"{a['program_file']} not found")
        split, T = ("pilot_train", a["tune_time_limit"]) if self.tune else (a["split"], a["time_limit"])
        logs = self.eval_logs_dir
        out = logs / "result.json"
        cmd = [a["evoscip_python"], str(DRIVER), "--seascip", a["seascip_root"], "--program", str(prog),
               "--split", split, "--time-limit", str(T), "--cores", a["cores"],
               "--workdir", str(logs / "work"), "--out", str(out)]
        if a.get("standalone_instance"):
            cmd += ["--standalone", a["standalone_instance"], "--standalone-time", str(a.get("standalone_time", 30))]
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=self.timeout)
        (logs / "driver_stdout.txt").write_text(p.stdout[-200000:])
        (logs / "driver_stderr.txt").write_text(p.stderr[-200000:])
        if p.returncode != 0 or not out.is_file():
            return self.fail(f"driver exit {p.returncode}", feedback=p.stderr[-4000:])
        r = json.loads(out.read_text())
        if not r["ok"] or r["F"] is None:
            msg = f"{r.get('failure_class')}: {r.get('failure_item') or ''}\n{(r.get('error_message') or '')[:3000]}"
            bad = [x for x in r.get("rows", []) if x.get("status") != "ok"][:5]
            for x in bad:
                msg += f"\n- {x['instance']}: {x.get('status')} {x.get('detail', '')[:300]}"
            return self.fail(f"evaluation failed ({r.get('failure_class')})", feedback=msg)
        sa = r.get("standalone")
        if a.get("standalone_instance") and not (sa or {}).get("ok"):
            return self.fail("standalone plugin check failed: " + str((sa or {}).get("why", "not run")),
                             feedback="The program scored F=%s in the harness, but `python -I -m sea_plugin x.cbf --program program.py` "
                                      "(only sea_plugin and program.py on sys.path) failed: %s\n%s"
                                      % (r["F"], (sa or {}).get("why"), ((sa or {}).get("stderr_tail") or "")[-3000:]))
        geo = "-" if r.get("geo_gap") is None else f"{r['geo_gap']:.4g}"
        lines = [f"split={split} T={T}s  F={r['F']:.4f}  n_finite={r['n_finite']}/{r['n_instances']}  geo_gap={geo}  "
                 f"opt={r['n_opt']}/{r['n_instances']}  feasible={r['n_feasible']}/{r['n_instances']}",
                 "instance | status | scip_status | gap | primal z | dual L | nodes | wall"]
        for x in sorted(r["rows"], key=lambda x: (not x.get("g_infinite"), -(x.get("g") or 0))):
            lines.append(f"{x['instance']} | {x.get('status')} | {x.get('scip_status')} | {_fmt_g(x)} | {x.get('z')} | "
                         f"{x.get('L')} | {x.get('nodes')} | {(x.get('wall') or 0):.0f}s")
        if sa:
            lines.append(f"standalone plugin check (python -I -m sea_plugin, {a.get('standalone_time', 30)} s): ok, "
                         f"status {(sa.get('result') or {}).get('status')}")
        lines.append(f"Per-instance run files (scip.log, report.json, candidate_output.txt): eval_logs/<attempt>/work/")
        return self.score(r["F"], explanation=f"n_finite={r['n_finite']} geo_gap={geo} opt={r['n_opt']} feasible={r['n_feasible']} ({split}, {T}s)",
                          feedback="\n".join(lines),
                          metadata={k: r[k] for k in ("split", "time_limit", "F", "n_finite", "geo_gap", "n_opt", "n_feasible", "n_instances")})
