"""Build and evaluate the full SCIP-SDP candidate with the DSDP backend."""
from __future__ import annotations

import math
import os
import re
import subprocess
from pathlib import Path

from coral.grader import TaskGrader


class Grader(TaskGrader):
    def describe_tune(self):
        return "Tune evaluates the same ten instances with a shorter time limit."

    def evaluate(self):
        a = self.args
        logs = self.eval_logs_dir
        build = logs / "build"
        source = Path(self.codebase_path)
        cmake = ["cmake", "-S", str(source), "-B", str(build),
                 "-DCMAKE_BUILD_TYPE=Release", "-DSDPS=dsdp",
                 "-DSCIP_DIR=" + a["scip_dir"],
                 "-DDSDP_INCLUDE_DIRS=" + a["dsdp_include"],
                 "-DDSDP_LIBRARY=" + a["dsdp_library"]]
        if a.get("cmake_prefix_path"):
            cmake.append("-DCMAKE_PREFIX_PATH=" + a["cmake_prefix_path"])
        for name, cmd in (("configure", cmake),
                          ("compile", ["cmake", "--build", str(build), "-j", str(a.get("build_jobs", 4))])):
            try:
                p = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
            except subprocess.TimeoutExpired:
                return self.fail(f"{name} timed out")
            (logs / (name + ".log")).write_text(p.stdout + p.stderr)
            if p.returncode:
                return self.fail(f"{name} failed", feedback=(p.stdout + p.stderr)[-4000:])
        instances = sorted(Path(a["instance_dir"]).glob("*/*.cbf"))
        if len(instances) != 10:
            return self.fail(f"expected 10 instances, found {len(instances)}")
        executable = build / "bin" / "scipsdp"
        seconds = int(a["tune_time_limit"] if self.tune else a["time_limit"])
        env = dict(os.environ, OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1")
        gaps, lines = [], []
        for instance in instances:
            cmd = [str(executable), "-c", "read " + str(instance), "-c", "set limits time " + str(seconds),
                   "-c", "set parallel maxnthreads 1", "-c", "optimize", "-c", "quit"]
            try:
                p = subprocess.run(cmd, capture_output=True, text=True, timeout=seconds + 30, env=env, cwd=logs)
                output = p.stdout + p.stderr
            except subprocess.TimeoutExpired:
                lines.append(f"{instance.name}: timeout")
                continue
            (logs / (instance.stem + ".log")).write_text(output)
            vals = []
            for label in ("Primal Bound", "Dual Bound"):
                match = re.search(r"^" + label + r"\s*:\s*([^\s]+)", output, re.MULTILINE)
                try:
                    vals.append(float(match.group(1)) if match else math.nan)
                except ValueError:
                    vals.append(math.nan)
            if p.returncode or not all(math.isfinite(x) and abs(x) < 1e19 for x in vals):
                lines.append(f"{instance.name}: no finite bounds or solver error")
                continue
            primal, dual = vals
            den = min(abs(primal), abs(dual))
            if abs(primal - dual) <= 1e-9:
                gap = 0.0
            elif den <= 1e-9 or (primal < 0 < dual) or (dual < 0 < primal):
                gap = math.inf
            else:
                gap = abs(primal - dual) / den
            if math.isfinite(gap):
                gaps.append(gap)
            lines.append(f"{instance.name}: primal={primal:g} dual={dual:g} gap={gap:g}")
        n = len(gaps)
        mean = sum(math.log1p(g) for g in gaps) / n if n else 0
        score = (n - 1 + 1 / (1 + mean)) / len(instances) if n else 0.0
        lines.append("Bounds and solutions are reported by the candidate, not independently verified.")
        return self.score(score, explanation=f"finite gaps: {n}/{len(instances)}", feedback="\n".join(lines))
