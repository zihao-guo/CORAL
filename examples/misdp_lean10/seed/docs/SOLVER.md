# s02_solver

Reference of `src/s02_solver` (stage 2: model the problem, run SCIP, check the result): the layer that runs ONE program on ONE instance of a problem type (MISDP is the type of the framework's task, `native` the
second one, section 13) inside SCIP 10.0.3 (PySCIPOpt 6.1.0) in a pinned subprocess and verifies the result. In this document and in the code, "the runtime" and `rt` (the handle in `register(model, inst, rt)`) mean this stage's
process around SCIP; the stage was called `s02_runtime` until 2026-11-22, and the word and the handle were kept. The previous interface (v3: a facade with runtime-owned plugins and certificates) is frozen at git tag `interface-v3`. Everything below was read
from the code of this tree; the measured SCIP / PySCIPOpt behaviour it relies on is in `docs/notes/open_interface_toy_tests.md`.

## 1. Purpose and the rule

The runtime only DEFINES and VERIFIES; every algorithmic choice belongs to the program.

* It defines the problem (for MISDP the variables, objective, linear rows and PSD blocks of the CBF file), what a legal solution is (for MISDP bounds,
  integrality, linear rows, and every PSD block with minimum eigenvalue >= -`numerics/feastol`), and the protocol (pinned parameters, time, one thread, seed).
  What is specific to a problem type lives in one module of `instance/` (section 13); everything else is generic.
* It verifies: the program is trusted with nothing it reports; the parent re-checks the incumbent, the objective, the bounds, the problem and the protocol
  against the instance file (section 9).
* The program registers real PySCIPOpt plugins in `register(model, inst, rt)` and may call the services of `rt` (section 4), which do only what a program cannot
  do in a few lines of PySCIPOpt and numpy.
* The runtime has no relaxator, cuts, branching rule or heuristic of its own, and no per-call time cap or back-off. Its only plugins are the constraint handlers of
  the problem type (MISDP: `sea_psd`, section 6; native: none) and `sea_trajectory` (event handler, section 9). Every plugin and parameter name starting
  with `sea_` is the runtime's.
* An empty program (`mode` `empty`) is stock SCIP plus the type's legality check (MISDP: on the LP relaxation plus the PSD check). It is correct and weak: branching on continuous variables
  alone does not converge (`docs/notes/open_interface_toy_tests.md`, case `extern_continuous`).

## 2. Layout

```text
src/s02_solver/
  instance/    the problem types: __init__.py (`get`, `Attached`), misdp.py and native.py (one descriptor module each, section 13);
               MISDP's own parts: build.py (CBF data -> SCIP model, row plan, problem fingerprint), data.py (the read-only `Instance`)
  constraint/  MISDP: psd.py (legality test, locks), handler.py (`sea_psd`)
  lb/          MISDP: node.py (node SDP: solve, install), cuts.py (eigenvector cuts), worker.py (the SDP worker process),
               dsdp/ (SCIP-SDP's SDP interface with DSDP: backend.py parent side, solve.py worker side, types.py, native/ with the
               vendored sources and libseasdpi.so)
  ub/          submit.py (point submission)
  run/         main.py (subprocess entry), protocol.py, program.py (loading, misuse guard), services.py (`rt`), capi.py (libscip calls
               PySCIPOpt lacks, ctypes), clock.py
  report/      verify.py (parent-side checks), record.py (flat `InstanceRecord`), stats.py (plugin statistics), trajectory.py
  launch/      sandbox.py (pinned subprocess), instance.py (one instance from the parent)
src/s01_frontend/ingest/cbf.py    the CBF reader (`parse_cbf`), used by `instance/misdp.py` only
```

## 3. One run, in order

The parent (`launch.instance.execute`) writes the program to `<work>/<split>/<name>/candidate.py`, deletes the old run files, and starts `s02_solver.run.main`
through `launch.sandbox.run_program` with `--problem TYPE --instance FILE --sha256 --time-limit T --r-rep R --seed-shift S [--program candidate.py]` (the sandbox adds `--instance-dir`
and `--output`). The launcher is copied to `program.py` in the work directory and runs the entry with `runpy`. Then `run.main`:

1. Sets the BLAS thread variables to 1 before numpy loads, parses the arguments, truncates `sys.argv`, starts the clock (origin: the parent's `time.monotonic()`
   read just before the spawn, passed as `SEASCIP_T0`), sends stdout and stderr to `candidate_output.txt`, and installs a `sys.unraisablehook` that keeps the
   first exception raised inside a callback.
2. Checks the instance sha256 (if given), takes the problem type `P = instance.get(--problem)`, reads the instance file (`P.read`), creates the model (output
   hidden, log `scip.log`), applies the protocol parameters (the generic ones, then `P.SETTINGS`), builds variables, objective and rows (`P.build`), lets the type
   attach its handlers and services (`P.attach`; MISDP: `sea_psd` and the SDP worker, started at the first node SDP), includes the trajectory handler, creates `rt`,
   stores the pinned parameters as wanted, and the problem fingerprint `built` (`P.fingerprint_model`).
3. With a program: reads it; `static_check` (compiles and defines `register` with three parameters); `install_guard`; `load` (executes the module); `lint`;
   `register(model, inst, rt)`. Then it checks that the stage is still PROBLEM, that the fingerprint `registered` equals `built`, and that no plugin the program
   added is named `sea_*`; it records the program's plugins and re-applies every pinned parameter the program changed (listed in
   `protocol.overridden_at_register`).
4. Sets `limits/time` = `T - r_rep - elapsed` (at least 0.5 s) and calls `optimize`. Afterwards the type's `close` runs (MISDP: the SDP worker is closed); an
   exception caught by the hook, or raised by `optimize`, is the failure `callback_exception`.
5. Reads the best solution, closes the trajectory, collects the report (section 9), writes `sol.json`, then `report.json`, and ends with `os._exit` (0, or 3
   after a failure). The parent then reads both files; unless the run was killed or failed it runs `report.verify`, `report.record` normalises the result and
   `s03_evolve/fitness.py` scores it.

| file | writer | content |
|---|---|---|
| `report.json` | run | the report (section 9) |
| `sol.json` | run | `{"y": [...]}`, SCIP's incumbent in instance variable order, or `{"feasible": false}` |
| `bounds.jsonl` | run | `{"kind":"primal","t","z"}` at each new incumbent, `{"kind":"global","t","L","nodes"}` when the global dual bound changed (minimisation space, `t` on the run clock) |
| `scip.log`, `scip_stats.json` | run | SCIP's log and its statistics (`writeStatisticsJson`) |
| `candidate_output.txt` | run | what the program and the runtime printed |
| `candidate.py`, `program.py`, `stdout.txt`, `stderr.txt`, `exec_window.json` | parent | the program, the launcher copy, the process streams (cut to 1 MiB at each end), core and time window |

## 4. The program contract

A program is a Python file with a top-level `def register(model, inst, rt)` of exactly three positional parameters. It may import any installed package;
`gurobipy` raises `ImportError` (`program.BLOCKED_MODULES`).

**`model`** is the PySCIPOpt `Model` in stage PROBLEM. It holds: variables `y0 ... y{n-1}` (integer columns are `BINARY` only when the CBF gives the bounds 0
and 1, else `INTEGER`; the others `CONTINUOUS`); the objective `c^T y + d`, minimised; one linear row `r{j}` per finite-sided CBF row (a ranged row as `r{j}_lo`
and `r{j}_hi`); one `sea_psd` constraint `psd{k}` per PSD block; the pinned parameters. A program may include plugins, set every parameter that is not pinned
(section 8), and add variables with objective 0 and constraints. It must not change the type, bounds or objective coefficient of an instance variable, the
objective offset or sense, or a row `r*`, leave the PROBLEM stage, add a variable with a nonzero objective, or name a plugin `sea_*`; each of these is the
failure `protocol` (section 5). Constraints a program adds are not part of the problem fingerprint.

**`inst`** is read-only (numpy arrays are not writeable; `B` and `Block.H` are copies) and carries no instance name, family or derived structure:

| attribute | meaning |
|---|---|
| `sense` | the original sense `"MIN"` / `"MAX"`; the data below are always in minimisation space (`c` and `d` negated for MAX) |
| `n`, `c`, `d` | number of variables, objective vector (n,), constant |
| `l`, `u` | bounds (n,), `+-inf` where the CBF gives none; the CBF files of `data/` state their bounds as rows, so these are mostly infinite |
| `int_idx`, `is_int` | indices of the integer columns; boolean mask |
| `B`, `b_lo`, `b_hi` | linear rows `b_lo <= B y <= b_hi` (CSR matrix, vectors) |
| `blocks` | tuple of PSD blocks `S_k(y) = A0 + sum_i y_i A_i >= 0`; each has `dim`, `A0` (dense), `H` (CSC (dim^2, n), column i = vec(A_i)), `A[i]` (sparse A_i, built on first use), `support` (columns with A_i != 0), `assemble(y)` |
| `y` | tuple of the original SCIP variables; index i is column i of every matrix |

**`rt`** is read-only. `rt.point`, `rt.extern_cands`, `rt.submit`, `rt.psd.add_cuts` and `rt.sdp.install` need the SOLVING stage (a callback)
and raise `RuntimeError` outside it (in `register`, for example: libscip's own stage checks are compiled out, so the C call would crash the process);
`rt.sdp.solve` then returns status `unavailable`; `rt.psd.check` and `rt.psd.eig_cuts` work at any time.

| call | returns | notes |
|---|---|---|
| `rt.T`, `rt.feastol` | float, float | the evaluation's time limit T (s); SCIP's `numerics/feastol` (`protocol.TOL` = 1e-4) |
| `rt.point(model)` | ndarray (n,), instance order | the relaxation solution if SCIP holds a valid one at this node, else the LP / pseudo solution |
| `rt.sdp.solve(model, time_limit=None)` | `NodeSdp` | the SDP relaxation of the current node (section 7); the limit is min(`time_limit`, SCIP's time left) |
| `rt.sdp.install(model, res, relax)` | `relaxexec` result dict | `res` from `rt.sdp.solve` in the same `relaxexec`; `relax` is the calling `Relax` |
| `rt.psd.check(y)` | `PsdCheck(ok, lam_min)` | the legality test of `sea_psd` (section 6); `lam_min` per block |
| `rt.psd.eig_cuts(y, blocks=None, per_block=1, tol=0.0)` | list of `Cut(block, coef, lhs, violation)` | for a unit vector v with v^T S_k(y) v < 0: `coef . y >= lhs`, `coef_i = v^T A_i v`, `lhs = -v^T A0 v`; v from the `per_block` most negative eigenvalues below `-tol`, per block |
| `rt.psd.add_cuts(model, cuts, owner=None, force=False)` | `(added, infeasible)` | global rows `coef . y >= lhs` named `psdcut<k>_<nrows>`; a cut is a `Cut` of `eig_cuts` or any object with `block` (int), `coef` (length n, instance order) and `lhs`, and a program's own cut must hold for every feasible y (its responsibility); `owner`: the calling `Sepa` (none: a row without owner); `infeasible`: the node is empty |
| `rt.extern_cands(model)` | list of `(i, value)` | SCIP's external branching candidates of this enforcement round: instance index, value |
| `rt.submit(model, y, heur=None)` | bool | `y` (instance order) as an original-space solution; SCIP checks bounds, integrality, rows and every constraint handler, `sea_psd` included; True iff SCIP stored it |

`add_cuts` moves a term whose coefficient is below 1e-12 times the largest into the left-hand side through the finite global bound. `submit` returns False for a
point of the wrong length or with a non-finite entry; it builds the solution with `createOrigSol` because a solution on transformed variables raises for a point
that differs from a value presolve fixed.

## 5. What fails a run, invalidates it or times it out

| outcome | when | effect |
|---|---|---|
| fatal `syntax`, `register_signature` | the code does not compile; no top-level `register` with three parameters (the parent checks this before it starts any run) | the program is rejected, the other instances are cancelled |
| fatal `import_error`, `lint` | executing the module raised (a blocked import included); a `Branchrule` subclass lacks `branchexeclp`, `branchexecext` or `branchexecps` (SCIP calls all three) | same |
| fatal `register_exception`, `protocol`, `callback_exception` | `register` raised (a guard `PermissionError` included); after `register`: not in the PROBLEM stage, problem changed, plugin named `sea_*`; the first exception from any callback, or from `optimize` | same |
| fatal `runtime_error` | an error of the runtime itself: instance sha256 mismatch, `--no-handlers` with a program, any unexpected exception (`run/main.py`) | same |
| fatal `crash`, `infrastructure_error` | no `report.json` and no kill; a `no_handlers` report, a report with another seed than the evaluation's, instance data missing or with another sha256 | same |
| `timeout` | the process group is alive at T + 5 s (`launch.instance.GRACE`): for example a callback that does not return | status `ok`, no verification, infinite gap; the evaluation stays eligible only if the kill was the run's own deadline (`kill_cause` `candidate_deadline`), else it is ineligible |
| invalid | `report.verify` returned codes (section 9) | status `ok`, `valid` false, one non-fatal failure per code, infinite gap, eligible |
| valid | none of the above | gap g = abs(PB - DB) / min(abs(PB), abs(DB)) of SCIP's final bounds; the fitness (`s03_evolve/fitness.py`, `gap-lex-v1`) is the number of instances with a finite gap, then the geometric-mean gap exp(mean log(1 + g)) - 1 over those (gaps are not capped) |

## 6. `sea_psd`: the definition of a legal solution

One constraint `psd{k}` per block (a handler without constraints gets no lock calls, section 10). The handler makes no algorithmic choice; it keeps illegal
points out and keeps the search from getting stuck. No separation, propagation or presolving (`sepafreq`, `propfreq`, `eagerfreq` -1, `maxprerounds` 0);
`enfopriority` and `chckpriority` are -2000000, SCIP-SDP's values (`cons_sdp.c:90-92`).

* **Legality** (`constraint/psd.py`). `lam_min(block, y)` assembles `A0 + sum_i y_i A_i` with every coordinate `|y_i| <= 1e-9` (SCIP's `SCIPisZero`,
  `numerics/epsilon`) set to 0, as SCIP-SDP's `computeFullSdpMatrix` omits the variables that are zero in SCIP's sense (`cons_sdp.c:411` and `:459`),
  symmetrises it and takes the smallest eigenvalue with dense LAPACK (`numpy.linalg.eigvalsh`) for every dimension; NaN when the point or the matrix is not
  finite or the eigensolver fails. A point is legal iff every block has `lam_min >= -numerics/feastol` (SCIP-SDP's `SCIPconsSdpCheckSdpCons`, `:666`); NaN is
  illegal. `rt.psd.check` and the parent's verification use this function. Consequence of the zero suppression: a point can be rejected although its true block
  is PSD, and accepted although it is not.
* **Check** (`conscheck`): INFEASIBLE if the solution is illegal, else FEASIBLE. A stored solution passed it, except one stored with `addSol`, which SCIP does
  not check (negative check `fake_incumbent`; the parent's `incumbent_infeasible` catches it).
* **Enforcement** (`consenfolp`, `consenfops`, `consenforelax`). A solution already infeasible for another handler is answered FEASIBLE (`objinfeasible` in
  `consenfops`: DIDNOTRUN). A legal point: FEASIBLE. Otherwise every unfixed active variable behind a column of `block.support` of a violated block becomes an
  external branching candidate (score 1, the point's value clipped to the local bounds) and the result is INFEASIBLE: SCIP then calls the program's
  `branchexecext` rules and, if none branches, its own pscost branching. An integral variable counts as fixed when `ceil(lb - feastol) >= floor(ub + feastol)`,
  a continuous one when `ub - lb <= epsilon`. With no candidate left SCIP could not branch (error `solve.c:4880`), so the result is CUTOFF: the node is empty
  for the float test, SCIP-SDP's leaf rule.
* **Locks** (`psd.lock_signs`, `consLockSdp`, `cons_sdp.c:6343`): per support column an up-lock if `A_i` has an eigenvalue below -1e-9, a down-lock if it has
  one above 1e-9, both if both; none for a column outside the support. `conslock` maps the counts as SCIP-SDP does.
* The report's `psd_handler` counts `enforce_feasible`, `enforce_branch`, `enforce_cutoff`, `check_rejected`.

## 7. The node SDP service

`rt.sdp.solve` solves the SDP relaxation of the focus node. Outside SOLVING or while probing it returns status `unavailable` (reason `not_solving_or_probing`);
with no SCIP time left, `time_limit` (`no_time_left`). An unsolved LP is first constructed and flushed (`constructLP`, `SCIPflushLP`; `relax_sdp.c:4440-4451`);
a cutoff by `constructLP` is `infeasible`.

* **What is solved.** The active transformed variables (`SCIPgetVars` order) with their internal objective and local bounds; ALL current LP rows (a row that
  cannot be read or mapped is left out and counted: `NodeSdp.complete` is False); every PSD block of the instance, with the columns whose variable is FIXED or
  has equal global bounds folded into `A0` (`fixAndAggrVars`, `cons_sdp.c:4538-4605`). Every instance column must be `LOOSE`, `COLUMN` or `FIXED`; an aggregated
  column, for example, makes the status `unavailable` (`unsupported_column_status`); stock presolve aggregates an instance variable on none of the 185
  benchmark instances (measured 2026-11-20), and `presolving/donotaggr` TRUE avoids it. Other reasons: `backend_unavailable` (library file missing),
  `no_active_variables`, `malformed_node_state`.
* **By which solver, where.** SCIP-SDP 4.4.0's solver interface (`sdpi`) with DSDP 5.8, compiled unmodified into `lb/dsdp/native/libseasdpi.so`
  (`native/README.txt`, `build_seasdpi.sh`) and called through ctypes by `lb/dsdp/solve.py`, which follows `relaxExecSdp` / `calcRelax` of SCIP-SDP step by step
  (`relax_sdp.c:769-958`, `:4665-5043`; the solver's gap tolerance and feasibility tolerance are the node's `numerics/feastol`). The call runs in the persistent worker (`lb/worker.py`: `python -I worker.py ...`,
  one per run, started at the first call, frames of length + pickle, dies with its parent), so that a solver overrun or `exit` costs only that solve. The solver
  gets the call's time limit; the worker is killed 1 s later (`time_limit`, reason `worker_killed_at_deadline`); a worker that ends is `failed`
  (`worker_exited`); the next call starts a new one. The report's `sdp_worker` counts `spawns`, `kills` (solves stopped at their limit or after a worker error; the final close is not counted), `solves`, `seconds`.
* **The answer.** `NodeSdp(status, bound, x, reason, stamp, active, x_active, complete)`; `status` is `optimal` (`bound` = objective, `x` in instance order),
  `infeasible`, `unbounded` (`bound` -inf), `bound_only` (a lower bound), `failed`, `time_limit` or `unavailable`. The solver's flags are mapped by the decision
  table of `relax_sdp.c:4214-4370`. A relaxator's "lowerbound" is a value of SCIP's transformed objective: (c^T y + d) - `model.getObjoffset(True)` -
  `model.getObjoffset(False)`, where `getObjoffset(True)` is `inst.d` and `getObjoffset(False)` is the objective contribution of the variables presolve fixed or
  aggregated (`misc/scaleobj` is pinned FALSE, so no scale factor enters); `rt.sdp.solve` returns its bound in this unit.
* **Installation** (`rt.sdp.install`):

| `NodeSdp` | `relaxexec` result |
|---|---|
| `optimal` | SUCCESS, `lowerbound` = objective; the point is also set as SCIP's relaxation solution if SCIP's objective of it equals the solver's within 1e-9 |
| `bound_only` (also an optimal answer with unreadable LP rows) | SUCCESS, `lowerbound` = bound, no solution |
| `unbounded` | SUCCESS, `lowerbound` = -infinity |
| `infeasible` (all LP rows read) | CUTOFF |
| `failed`, `time_limit`, `unavailable`, or a stamp that differs | DIDNOTRUN |

  The stamp is (node number, number of LP rows, digest of all local bounds); a result made at another node, or before the bounds or rows changed, is refused.
  SCIP enforces a relaxation solution through `consenforelax` of `sea_psd`.
* **What is trusted.** The solver's bound and point at the solver's tolerance, as SCIP-SDP trusts them; nothing is re-verified at the node. The parent checks
  the final dual bound against the incumbent and the reference (section 9).

## 8. The protocol

Pinned values: `parallel/maxnthreads` and `lp/threads` 1; `timing/clocktype` 2 (wall clock); `numerics/feastol` `protocol.TOL` = 1e-4, the framework's one tolerance;
`randomization/randomseedshift` the evaluation seed (`--seed-shift`); `limits/time` T - r_rep - setup time, set right before the solve; and the `SETTINGS` of the
problem type (MISDP: `presolving/donotmultaggr` TRUE, `misc/scaleobj` FALSE; native: none). Pinned are these and every parameter under `limits/`, `parallel/`,
`timing/`, `numerics/`, `randomization/` and `constraints/sea_` (SCIP's default unless listed; `protocol.PINNED_PREFIXES`, `PINNED_EXACT`). All others are free. A change made in `register` is undone
and listed; a change made during the solve is the verdict `protocol_changed`.

* **One tolerance.** `protocol.TOL` = 1e-4 is the only tolerance with which a solution or a solver's answer is accepted: `numerics/feastol` (and with it `rt.feastol`, the
  `sea_psd` eigenvalue test and its fixed-variable tests, the infeasibility test of `psd.add_cuts`, the node SDP solver's gap and feasibility tolerances) and every check of
  `report.verify`. These numbers stay and are no acceptance tolerance: SCIP's `numerics/epsilon` 1e-9 and `constraint/psd.py` `EPSILON` (the zero threshold), `lb/node.py`
  `OBJ_TOL` 1e-9 (a float-identity guard), `limits/gap` 0, SCIP's internal LP numerics (`dualfeastol`, `sumepsilon`), `lb/cuts.py` `COEF_ZERO`, the infinity guards, the internals
  of the vendored solver sources. The SCIP-SDP reference results (section 9) were produced at 1e-5.

* **Time.** T is the evaluation's limit (600 s in `cfg/hyperparameters.yaml`), `r_rep` the report reserve (5 s). SCIP stops itself at `T - r_rep` counted from
  the spawn. The parent kills the process group at T + 5 s; SCIP cannot interrupt a Python callback that does not return, so that run ends as a `timeout`.
* **One thread.** `OMP_NUM_THREADS`, `OPENBLAS_NUM_THREADS`, `MKL_NUM_THREADS`, `NUMEXPR_NUM_THREADS` = 1 in the child environment and again at import of
  `run.main`; SCIP and LP threads 1; one core with `taskset`. The SDP worker gets the same variables and OpenBLAS is forced to 1 thread.
* **Seed.** The seed shift is an argument and is reported; a report with another seed than the evaluation's is `infrastructure_error`.
* **Isolation** (`launch/sandbox.py`): `taskset` one core, `unshare -rn` (no network, unless the evaluation disables it), `prlimit` (address space 16 GiB, file
  size 64 MiB, no core dumps), `PYTHONHASHSEED=0`, its own session (the group is killed at the end, and leftover processes whose working directory is the run
  directory are killed). In the process (`run/program.py`) an audit hook checks calls made from frames of the program file: a path may be opened inside the work
  directory, and read-only for the instance file and the library directories; starting a process is refused (the runtime starts the SDP worker itself); `TMPDIR`
  is the work directory; `sys.argv` is cut to the program name; `gurobipy` cannot be imported. This is a misuse guard, not a sandbox: what the program does is
  verified by the parent.

## 9. The report and the parent-side verification

`report.json` of a finished run: `schema` (`seascip.v4.report/1`), `instance` (`<family>__<stem>`), `family`, `sha256`, `sense`, `T`, `r_rep`, `seed_shift`,
`mode` (`program`, `empty`, `no_handlers`), `status` `ok`, `failure_class`, `message`, `traceback`; `fingerprint` (`built`, `registered` with a program, `solved`:
digests of the ORIGINAL problem as SCIP holds it: types, bounds, objective, offset, sense, the rows `r*` (MISDP), the number of added variables with a nonzero
objective); `protocol` (`overridden_at_register`, `differences_after_solve` {parameter: [wanted, found]}, `numerics`); `program_plugins` {kind: names}; `timing`
(`setup_seconds`, `solve_end`, `peak_wall`); `scip` (`status`, `nodes`, `lp_iterations`, `solving_time`, `primal`, `dual`, `version`; `primal` only with an
incumbent, `dual` only when finite; both in minimisation space whatever the sense of the problem); `plugins` [{`name`, `type`, `calls`, `time_s`}] from SCIP's
statistics; the type's own fields (MISDP: `psd_handler`, `sdp_worker`). A failed run writes `schema`, `status` `failed`, `failure_class`, `message`, `traceback`, `timing`. `sea_trajectory` writes `bounds.jsonl`.

`report.verify(report, y, data, P)` returns the codes below (an empty list: valid). SCIP status `infeasible` is read as dual bound +infinity. Every tolerance is `protocol.TOL` = 1e-4:
for MISDP bounds and rows relative to max(1, |bound|), integrality and `lam_min` absolute; the objective, the bounds against the incumbent and the reference relative to max(1, |value|).

| code | condition | text shown to the program |
|---|---|---|
| `problem_changed` | a fingerprint in the report differs from the instance file's (`P.fingerprint`), or none is present | the program changed the problem (a variable, the objective or a row of the instance) |
| `protocol_changed` | a pinned parameter differs after the solve, or `numerics/feastol` is not `TOL` | a protocol parameter (limits, numerics, timing, parallel, randomization, the runtime's constraint handlers) was changed |
| `incumbent_infeasible` | a primal bound is reported but `y` is missing or `P.feasible` refuses it (MISDP: violates a bound, row or integrality, or has a block with `lam_min < -1e-4`, section 6) | the reported incumbent is not a feasible solution of the instance |
| `incumbent_objective` | `P.objective` (MISDP: `c^T y + d`) differs from the reported primal bound by more than `TOL` | the reported primal bound is not the objective value of the reported incumbent |
| `bound_above_incumbent` | the dual bound exceeds the verified incumbent's objective by more than `TOL` | the reported dual bound exceeds the objective of the incumbent |
| `bound_above_reference` | the dual bound exceeds the best value a reference solver attained by more than `TOL` | the reported dual bound is not a valid lower bound for this instance |
| `incumbent_below_reference` | the primal bound is below the reference solver's proven bound by more than `TOL` | the reported incumbent value is better than the proven optimum of this instance |

The reference values are `P.REFERENCES`, for MISDP SCIP-SDP 4.4.0 results (`res/baseline/misdp/scipsdp440_{3600,600}s/results.csv`); they are used only to decide validity. `verify` returns
codes, and the texts above contain no number, so no reference value reaches the program or an LLM. An instance without a reference row, or whose reference rows
contradict each other, gets no reference check.

`report.record.normalise` takes the first match: a `no_handlers` report, or a seed other than the evaluation's, is `infrastructure_error`; a failed report is fatal
under its class (a class that is not lower-case snake case, or is reserved, becomes `invalid_failure_class`); a killed process is a `timeout`; no report is
`crash`; otherwise the observation with the verdict codes.

## 10. PySCIPOpt / SCIP behaviour the runtime relies on

Measured in `docs/notes/open_interface_toy_tests.md` (SCIP 10.0.3, PySCIPOpt 6.1) unless noted.

* A Python constraint handler without constraints gets no lock calls, and presolve then fixes its variables wrongly: one constraint per block. `conslock` is
  called for original and transformed constraints, and at model teardown once more with a dead reference (`ReferenceError`).
* INFEASIBLE with external candidates: a program's `branchexecext` is called first; if it declines, SCIP's pscost branches. With no candidate and unfixed
  integer variables SCIP branches on its pseudo candidates; with all fixed the node is cut off; with no usable candidate on continuous variables SCIP stops with
  an error (`optimize` raises): the CUTOFF rule of section 6.
* An exception in a callback makes `optimize` raise `Exception: SCIP: unspecified error!`; `sys.unraisablehook` receives the original exception.
* Relaxators stack (all run at every node); a valid relaxation solution is enforced through `consenforelax`.
* `setSolVal` on a transformed solution raises for a point that differs from a value presolve fixed; an original-space solution with `trySol` is stored within
  `feastol`, and `trySol` returns False for a duplicate of a stored solution.
* PySCIPOpt 6.1 has no getter for the relaxation solution or the external candidates and no `SCIPcreateEmptyRowCons`: `run/capi.py` calls libscip through ctypes
  (`SONAME` `libscip.so.10.0`), where stage guards are compiled out (`docs/notes/relaxsol_toy_report.md`).
* `PY_SCIP_HEURTIMING` has no `AFTERNODE`; use `AFTERLPNODE | AFTERPSEUDONODE`. `writeStatisticsJson` gives calls and time per plugin.

## 11. Pitfalls for program authors

* `rt.sdp.install` takes the result of the `relaxexec` that solved; a bound change or cut in between makes it answer DIDNOTRUN. `NodeSdp.bound` is in internal
  units: return it through `install`.
* A `Branchrule` needs all three of `branchexeclp`, `branchexecext`, `branchexecps` (return DIDNOTRUN from those you do not use).
* An exception in a callback ends the run as `callback_exception`; handle what can fail.
* A pinned parameter set in `register` is reset; one set in a callback invalidates the instance (`protocol_changed`).
* A dual bound that the reference or the incumbent contradicts invalidates the instance (negative check `fake_bound`).
* Most bounds in `data/` are rows of `inst.B`, not entries of `inst.l` and `inst.u`.
* A program's own enforcement of a violated PSD block must act on every violated point for the whole solve. If it stops acting (rationed by a time account that is used up, or
  FEASIBLE / DIDNOTRUN on a violated point), the point is left to `sea_psd`, which can only offer the unfixed variables for branching, continuous ones included; on an unbounded
  continuous variable SCIP starts spatial branching (its log: "Starting spatial branch-and-bound on unbounded variable ... cannot guarantee finite termination") and the run
  usually ends as `callback_exception` (`SCIP: error in LP solver`, unresolved numerical troubles in the LP). Enforce with a cut that cuts the point off or the node SDP;
  ration separation rounds at non-violated points, heuristics and optional relaxations instead.
* A native solver called in the program's process (clarabel, scs) can neither be stopped at a deadline nor survive its own abort or out-of-memory (the run ends as `crash`);
  the runtime offers no isolation for it: limit the size and the time of such a call.

## 12. Running things by hand

```bash
cd src && python -m s02_solver.run.main --problem misdp --instance FILE.cbf [--program P.py] --output DIR/sol.json --time-limit 60 [--r-rep 5] [--seed-shift 0] [--no-handlers]
python -B scripts/solver_negative_checks.py --out DIR [--core 20] [--cbf FILE.cbf] [--T 30] [--only syntax,fake_bound]
python -B scripts/run_val.py --run RUN_DIR --eval-dir DIR --program P.py --horizons 600 --instances family__stem,... --cores 48-95 --workers 4
python scripts/run_ablation.py [--data-root D] [--split train] [--workers 24] [--time-limit 120] [--cores 48-95] [--force]
```

* `run.main` runs in the current process, without sandbox or parent-side verification, and writes the files of section 3 into `DIR`. `--no-handlers` leaves out the
  type's handlers (MISDP: the PSD blocks, stock SCIP on the linear part; no program); its result is never a result of the problem.
* `solver_negative_checks.py` runs one small program per trust risk (`CASES` in the script: `empty`, `syntax`, `callback_raises`, `import_gurobipy`,
  `fake_incumbent`, `fake_bound`, `stuck_frame`, ...) through the real launch path and the parent's verification, and prints the expected and the observed
  outcome (`fatal:<class>`, `invalid:<codes>`, `timeout`, `valid`).
* `run_val.py` runs a program (`--program`, needs `--eval-dir`; default: the frozen selection of the finished run `--run`) on the evolution split under the
  conditions of the test runs and writes `val_<T>.json` and `work/val_<T>/<instance>/` below `--eval-dir`.
* `run_ablation.py` runs `--no-handlers` on every instance of a split through the sandbox and writes `<data root>/ablation_120s.json`.

## 13. Problem types

A problem type is one plain module in `instance/` (`instance.get(name)` returns it; `misdp`, `native`). The generic runtime (`run/`, `report/`, `launch/`)
calls only this interface, documented in `instance/__init__.py`:

| item | meaning |
|---|---|
| `NAME`, `SETTINGS`, `REFERENCES` | the type's name; the parameters it pins beyond the generic protocol (section 8); repo-relative reference result files, or `()` |
| `read(path)` | the instance file as data with `.sense` ("MIN" / "MAX"); read by the child and, cached, by the parent |
| `build(model, data)` | the variables, objective and rows on the PROBLEM-stage model; returns `inst` with `n`, `y` (the original variables), `sense` |
| `attach(model, inst, feastol, spawn, legality)` | the type's constraint handlers and services: `Attached(handlers, services, close, report)` (names of the handlers included; extra attributes of `rt`; called after `optimize`; extra report fields) |
| `fingerprint(data)`, `fingerprint_model(model, inst)` | the digest of the original problem from the file alone (the parent's expectation) and from the model as SCIP holds it now |
| `feasible(data, y, tol)`, `objective(data, y)` | `y` (instance order) is a legal solution of the original instance; its objective in minimisation space |

**MISDP** (`instance/misdp.py`) is the CBF format: the data is the parsed CBF, `build` is `instance/build.py` plus the read-only `Instance` of section 4,
`attach` includes `sea_psd` (section 6; not with `legality` False) and the SDP worker and supplies `rt.sdp` and `rt.psd`, `SETTINGS` and `REFERENCES` are those of
sections 8 and 9. It is the only module that imports the CBF reader, `constraint/` and `lb/`.

**native** (`instance/native.py`) is any file SCIP reads itself (LP, MPS, CIP, ...): `read` and `build` are `readProblem`, `inst` holds the sense, `n`, the original
variables and the names of the original constraints, there are no handlers, no services (no `rt.sdp`, no `rt.psd`) and no references. The fingerprint covers the
variables (type, bounds, objective), the sense, the offset and, for every original constraint, its name, handler and sides (and, when it is linear, its coefficients).
`feasible` loads the file into a fresh model with `numerics/feastol` = `tol` and asks SCIP's `checkSol` (original solution, all constraints). A maximisation problem
is reported in minimisation space (`primal`, `dual`, `bounds.jsonl`). It has no reference results, so the parent does not detect an invalid constraint, cut or bound that a program adds (SCIP still re-checks the incumbent on the original problem in `feasible`). It is only a proof that the structure is generic: no task, prompt or evolution uses it.
