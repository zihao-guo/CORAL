# s02_solver: 建模、运行 SCIP、检查结果

This stage runs one program on one instance in SCIP and checks the answer. It reads a program and an instance file and
hands on one flat result record (status, bounds, incumbent, failure class) that `s03_evolve` scores. The model and the
PSD constraint handler come from `sea_plugin`; every algorithmic choice belongs to the program. This stage only fixes
the rules (the SCIP parameters, what a legal solution is) and verifies the result in the parent process, which trusts
nothing the program reports.

* `scip_protocol.py`: the SCIP parameters every run pins, the check that they stayed pinned, and the grace time before a kill.
* `launch.py`: the parent side: starts one instance in a subprocess on one CPU, by default without network and with memory limits, and returns the verified record.
* `solve.py`: the subprocess: loads the program, solves the instance, writes the report and the plugin statistics.
* `bound_trajectory.py`: records the bounds over time (`bounds.jsonl`) with a SCIP event handler.
* `program_guard.py`: loads a program: static checks, and a guard against misuse of files and processes (a misuse guard, not a sandbox).
* `verify_result.py`: the parent-side check of a result: re-checks the incumbent against the instance file and tests the bounds.
* `normalize_result.py`: turns a finished run into one flat record and a failure class.
