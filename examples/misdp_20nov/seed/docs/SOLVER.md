# The SEA-SCIP program contract (branch 20Nov_lean, SCIP 10.1.0, PySCIPOpt 6.1.0)

This is the text SEA-SCIP's own LLM coder receives (src/llm/prompts/shared/*.txt of branch 20Nov_lean), unchanged except
that the placeholders are filled in.

THE PRODUCT IS A PLUGIN FOR A STOCK SCIP. Your `program.py` together with SEA-SCIP's package `sea_plugin` (read-only copy
in docs/seascip_src/sea_plugin/) must solve an instance in a plain PySCIPOpt script, without any of the evolution framework:

    from pyscipopt import Model
    import sea_plugin
    model = Model(); sea_plugin.include(model, "program.py"); model.readProblem("x.cbf"); model.optimize()

The grader evaluates exactly this way (s02_solver/solve.py calls `sea_plugin.include`), and after every successful eval it
also runs `python -I -m sea_plugin x.cbf --program program.py` in a clean interpreter that sees only a copy of `sea_plugin`
and your program: a program that imports the framework or anything else not installed fails the eval.

This CORAL run has no Lean individual: `rt.lean.available()` returns (False, reason) and every rt.lean member does nothing.

# Task: mixed-integer semidefinite programs (MISDP)

Every instance is

    min c^T y + d   s.t.   S_k(y) = A_0^k + sum_i y_i A_i^k ⪰ 0 for every block k,   b_lo ≤ B y ≤ b_hi,   l ≤ y ≤ u,   y_i integer for i in int_idx,

"⪰ 0" meaning positive semidefinite. Instances come from five problem classes and carry no label:

- truss topology design: integer bar variables y_i ≥ 0 with a volume objective, and for each load case f a block [τ, f^T; f, K(y)] ⪰ 0 with the stiffness matrix K(y) = K_0 + sum_i y_i K_i (each K_i PSD and of low rank), which by the Schur complement bounds the compliance f^T K(y)^{-1} f by τ;
- minimum k-partition: binary y_ab (vertices a and b in the same part) with the objective sum w_ab y_ab, and one block X ⪰ 0 with unit diagonal and X_ab = (k y_ab - 1)/(k - 1);
- cardinality-constrained least squares: binary z_j (feature j selected), a row sum_j z_j ≤ k and the objective t, with the block [P(z), b; b^T, t] ⪰ 0, P(z) = P_0 + sum_j z_j A_j, which bounds the squared residual b^T P(z)^{-1} b by t;
- restricted isometry constants: a symmetric matrix X ⪰ 0 (one free variable per entry) with trace X = 1, binary z_j with |X_ij| ≤ z_j and a row sum_j z_j ≤ k, minimising or maximising the linear objective <A^T A, X> (the smallest or largest eigenvalue of A^T A over supports of k columns);
- random MISDPs: one dense linear matrix inequality A_0 + sum_i y_i A_i ⪰ 0 with random matrices over binary and free continuous variables and a random linear objective (in some instances every A_i is a rank-one PSD matrix).

SCIP 10.1.0 has no constraint type for S(y) ⪰ 0 and no eigenvalue expression. The program makes SCIP solve these instances: it is a set of PySCIPOpt plugins, parameters and model additions that SCIP runs in one solve per instance, as the section "The program and the runtime" describes.

# Fitness

Fitness (gap-lex-v1) compares programs by two numbers measured on the training instances, in this order. First, n_finite, the number of instances with a finite SCIP gap: more is better. Second, for programs with the same n_finite, the geometric-mean gap over those instances: lower is better. The geometric-mean gap is exp(m) - 1, where m is the mean of log(1 + g) over the instances with a finite gap g. Gaps are not capped: every finite gap enters with its own value. For each instance PB is the incumbent objective that the run reports and DB is the final global dual bound, both in minimisation space, and g = abs(PB - DB) / min(abs(PB), abs(DB)). As in SCIPcomputeGap, abs(PB - DB) <= 1e-9 gives g = 0; otherwise a bound within 1e-9 of zero, a bound of magnitude at least 1e20, or opposite signs gives an infinite gap. A run that reports no incumbent, has no valid dual bound, fails the runtime's verification, is killed at the wall clock or has a fatal failure also has an infinite gap, and so does an instance without a result. An infinite gap does not enter the geometric mean; it lowers n_finite. Hence any finite gap, however large, is better than an infinite one, and making one more gap finite always improves the fitness even if the geometric-mean gap rises. Reporting an incumbent earns nothing by itself: only a dual bound that makes the gap finite counts. The best fitness is n_finite = n (every instance) with geometric-mean gap 0. Two counts are reported next to it: n_opt = the instances for which SCIP reports status optimal (PB and DB meet within SCIP's tolerance) and n_feasible = the instances for which the run reports an incumbent. They only break ties between programs with the same n_finite and geometric-mean gap. A new program replaces its island's incumbent only if it has more finite gaps, or the same number (at least one) and an m lower by more than a small fixed margin (on the scale of log(1 + g)). A wall-clock kill at the per-instance limit (T + 5 s, the candidate deadline) gives that instance an infinite gap and the evaluation stays eligible; any other wall-clock kill, a missing instance, or a fatal failure (a syntax or import error, an exception in register() or in any callback, a protocol violation at register time) makes the program ineligible. PB and DB are the values of SCIP's final report; the runtime re-checks them afterwards (problem unchanged, protocol parameters unchanged, the incumbent feasible for the instance, the dual bound valid) and an instance that fails this verification has an infinite gap, while the program stays eligible. Metadata-routing ban: instance names, family labels, reported scores and levels may not determine program behaviour; decisions must use model data supplied by the interface.


# The program and the runtime

A program is one Python module with a top-level function `register(model, inst, rt)` (exactly these three parameters). For each instance the runtime builds the SCIP 10.1.0 model, calls `register` once and then runs one SCIP solve, single-threaded, with every plugin the program included:

- `model` is the real `pyscipopt.Model` (PySCIPOpt 6.1), in stage PROBLEM. It already holds the variables `y0`, ..., `y<n-1>` (binary, integer or continuous, with the instance's bounds), the objective "minimise c^T y + d", the linear rows `r<j>` (a ranged row as `r<j>_lo` and `r<j>_hi`), the runtime's constraint handler `sea_psd` with one constraint `psd<k>` per PSD block, and the protocol parameters.
- In `register` the program includes any PySCIPOpt plugins it wants (Conshdlr, Relax, Sepa, Prop, Branchrule, Heur, Presol, Nodesel, Eventhdlr, Cutsel), sets any SCIP parameter that the protocol does not pin, and may add constraints, cuts and variables with objective coefficient 0. It returns nothing and does not start the solve.
- A program may import the standard library, numpy, scipy, pyscipopt, any installed optimisation package and `sea_plugin`; it must not import the evolution framework (`s01_frontend`, `s02_solver`, `s03_evolve`, `common`, `llm`, `main`, `evaluate`, `alternate`): it has to run without the framework, and a program that imports it is rejected.

## What the runtime does and does not do

The runtime defines the problem and verifies the result; it makes no algorithmic choice. It has no relaxator, no cuts, no branching rule and no heuristic of its own, no per-call time caps and no back-off. Its handler `sea_psd` only
(a) checks PSD legality of a point: every block S_k(y) = A_0^k + sum_i y_i A_i^k has minimum eigenvalue >= -feastol (feastol = 1e-4, the framework's one tolerance, in the form of SCIP-SDP's float test);
(b) in enforcement (of LP, relaxation and pseudo solutions; enforcement priority -2000000) returns FEASIBLE for a legal point; otherwise it gives the unfixed variables of the violated blocks to SCIP as external branching candidates, all with the same score, and returns INFEASIBLE; when all of them are fixed it returns CUTOFF;
(c) adds one-sided variable locks (the directions in which a variable can destroy PSD-ness).
An empty program is therefore stock SCIP on the LP relaxation of the linear part plus this check, branching on PSD violations, which does not converge when the violated block has continuous variables: a weak baseline, by design. Every bound beyond the LP, every cut and every good point comes from the program.

## `inst`: the instance (read-only numpy / scipy copies)

`sense` ("MIN" or "MAX", the original sense; `c` and `d` are already negated for a MAX instance, so SCIP always minimises c^T y + d), `n`, `c`, `d`, `l`, `u` (bounds, ±inf when absent), `int_idx` (indices of the integer variables), `is_int` (bool per variable), `B` (scipy CSR; the rows are b_lo <= B y <= b_hi), `b_lo`, `b_hi` (±inf when absent), `blocks` (a tuple) and `y` (a tuple of the original SCIP variables; index i is column i of every matrix). A block `inst.blocks[k]` has `dim`, `A0` (dense, dim x dim), `H` (scipy CSC; column i = vec(A_i), row-major), `A[i]` (A_i as a sparse dim x dim matrix, built on first use), `support` (the indices i with a nonzero A_i) and `assemble(y)` (the dense matrix S_k(y)). The instance has no name: no instance or family name and no reference value is visible to a program or in any feedback; decide from the data.

## `rt`: the runtime services (read-only; each does nothing unless called)

- `rt.T` (float): the per-instance time limit T in seconds. `rt.feastol` (float): 1e-4.
- Stage: `rt.point`, `rt.extern_cands`, `rt.submit`, `rt.psd.add_cuts` and `rt.sdp.install` need the solve (stage SOLVING, i.e. a callback) and raise RuntimeError outside it, in `register` for example; `rt.sdp.solve` then returns status "unavailable"; `rt.psd.check` works at any time.
- `rt.point(model) -> ndarray` (length n, instance order): the relaxation solution when SCIP holds a valid one at the current node, else the LP or pseudo solution.
- `rt.sdp.solve(model, time_limit=None) -> NodeSdp`: solves the SDP relaxation of the current node (the PSD blocks, SCIP's local bounds and all current LP rows, cuts included) with SCIP-SDP's own SDP interface (DSDP) in a separate worker process, under min(time_limit, SCIP's time left); the worker is stopped shortly after that limit. There is no other cap: pass `time_limit` to bound one solve. Fields: `status` ("optimal", "infeasible", "unbounded", "bound_only", "failed", "time_limit" or "unavailable"); `bound` (optimal: the objective; bound_only: a lower bound; unbounded: -inf; otherwise None; in SCIP's transformed objective, the unit of a relaxator's "lowerbound"); `x` (optimal only: the solution in instance order, read-only); `reason` (text for the other statuses); `complete` (every LP row could be read). It may be called in any callback during the solve, but not while probing or diving (status "unavailable"); with an unsolved LP it constructs and flushes the LP first. The solver's answer is trusted, as in SCIP-SDP.
- `rt.sdp.install(model, res, relax) -> dict`: the return value for `relaxexec`, called by the same `relaxexec` that called `rt.sdp.solve`, with nothing changed in between. optimal: SUCCESS with "lowerbound", and `res.x` becomes the node's relaxation solution, which SCIP then enforces; bound_only: SUCCESS with "lowerbound"; unbounded: SUCCESS with lowerbound -inf; infeasible (with `complete`): CUTOFF; otherwise DIDNOTRUN. A result from another node or from before a change of bounds or LP rows gives DIDNOTRUN.
- `rt.psd.check(y) -> PsdCheck(ok, lam_min)`: the legality test of `sea_psd` (`lam_min`: a tuple, the minimum eigenvalue per block, NaN when it cannot be computed). Usable anywhere.
- `rt.psd.add_cuts(model, cuts, owner=None, force=False) -> (added, infeasible)`: adds the program's own cuts as global SCIP rows coef . y >= lhs. A cut is any object with `block` (an int, used in the row name), `coef` (length n, instance order) and `lhs`; it must hold for every feasible y (the program's responsibility). `owner`: the calling Sepa object; otherwise the rows have no owner, as a Conshdlr or Relax needs. `infeasible` True means a row is violated by every point of the node: return CUTOFF. Call it from `sepaexeclp`, `conssepalp`, `consenfolp` or `relaxexec` and then return SEPARATED; never from `consenfops` (SCIP rejects cuts in pseudo enforcement).
- `rt.lean.available() -> (ok, reason)`: whether this run has a Lean cut source that works; the value is false exactly when it does not, and it unpacks as the pair. `rt.lean.sepa(freq=, maxdepth=, rounds=, max_cuts=) -> Sepa`: a separator that the program includes itself with `model.includeSepa(...)`: `freq` is SCIP's separator frequency, `maxdepth` its deepest depth, `rounds` its calls per node and `max_cuts` the rows it adds per call; by default it runs at the root only. `rt.lean.cuts(model, y=None, per_block=8, time_limit=None)` returns a list of cuts and `rt.lean.add(model, cuts, owner=None) -> (added, infeasible)` adds them as global rows, for a program that calls the source from its own callback. `add` accepts only cuts that this run's `rt.lean.cuts(...)` returned, unchanged: anything else is refused and counted (`foreign`). A row is handed to SCIP's separation storage, and SCIP may still discard a redundant row; a row that SCIP altered while it was built is not submitted and is counted (`changed_by_scip`). `rt.lean.stats`: the counters of the source (calls, cuts, rows, dropped by reason, failures, seconds), which the feedback also reports; `rows` counts the rows handed to SCIP, and the reasons of `dropped` include `changed_by_scip` and `foreign`. The cuts are produced by a Lean program that was checked before the run: each is valid for every solution the verification accepts. A call costs time inside T: from tens of milliseconds to some seconds by instance size, and the first call starts a process, which takes about one to a few seconds. When no Lean program is configured or Lean fails, `available()` is False and the solve goes on: every member above still exists and does nothing (`sepa(...)` is a separator that adds nothing, `cuts` returns `[]`, `add` returns `(0, False)`, `stats` is zero). A row that cannot be converted rigorously (a variable without finite bounds) is dropped and counted.
- `rt.extern_cands(model) -> [(i, value)]`: SCIP's current external branching candidates as instance indices with their candidate values (PySCIPOpt has no getter); use it in `branchexecext`.
- `rt.submit(model, y, heur=None) -> bool`: offers y (instance order) to SCIP as a solution of the original problem; SCIP checks bounds, integrality, rows and every constraint handler, `sea_psd` included, and stores it if it is feasible. True iff stored (False also for a duplicate). Pass the calling Heur as `heur` to credit it.

## What a program may and may not do

- Libraries: numpy, scipy, pyscipopt, scs, clarabel, networkx and the Python standard library. A program imports nothing from the framework (no `s02_solver`, `common`, `s01_frontend`, `s03_evolve`, `llm` or `evaluate` module): it has `model`, `inst`, `rt` and these libraries. `import gurobipy` raises ImportError: SCIP is the only optimizer. A program's own SCS or Clarabel solve runs in the program's process with no limit from the runtime. Clarabel checks its time limit between iterations only and can run far past it, and an allocation failure or a crash of the library ends the whole run (failure class `crash`).
- Pinned parameters (the protocol): `limits/*`, `parallel/*`, `timing/*`, `numerics/*`, `randomization/*`, `constraints/sea_psd/*`, `lp/threads`, `presolving/donotmultaggr` (TRUE: every y stays a column, fixed or aggregated but never multi-aggregated) and `misc/scaleobj` (FALSE). Setting one in `register` has no effect: the runtime resets it and the feedback lists it. Changing one during the solve makes the result invalid. Every other parameter is free (for example `lp/solvefreq`, `separating/*`, `branching/*`, `heuristics/*`, `presolving/*`, `nodeselection/*`).
- The problem itself: do not change a variable's type, bounds or objective coefficient, the objective offset or sense, or a row of the instance; added variables have objective coefficient 0. A change in `register` is fatal; a change during the solve makes the result invalid. Domain reductions in callbacks (`tightenVarLb`, branching, ...) are search decisions, not changes of the problem.
- Names: plugin names starting with `sea_` are reserved for the runtime (fatal); the variable, row and constraint names above belong to the runtime.
- Files and processes: a program may read and write only its working directory (the current and the temporary directory) and read the libraries; it starts no process. A refused call raises PermissionError.
- `register` leaves the model in stage PROBLEM (no `optimize`, `presolve` or transformation).

## How SCIP calls the plugins

Before the search SCIP presolves once (presolvers, propagators and constraint handlers by priority). Presolve may fix and aggregate variables, so callbacks work on transformed variables (`model.getTransformedVar(inst.y[i])`), of which there may be fewer than n. Then, at every node:
1. domain propagation (Prop plugins and the handlers' `consprop`, by priority);
2. relaxators with priority >= 0, by decreasing priority;
3. the node LP, when `lp/solvefreq` selects the node, with its separation rounds: in each round the separators and the handlers' `conssepalp` by priority, then the LP is solved again with the new cuts. Rounds continue while cuts are found and the bound moves: SCIP's defaults for `separating/maxroundsroot` and `separating/maxrounds` are -1 (unlimited), the stall limits `separating/maxstallroundsroot` 10 and `separating/maxstallrounds` 1;
4. relaxators with priority < 0, by decreasing priority, after the LP. Several relaxators coexist: SCIP calls each one its frequency selects, the node's lower bound is the largest "lowerbound" any of them returns, and only one relaxation solution can be valid at a node (an install replaces the previous one);
5. primal heuristics at their timings (before the node, during and after the LP loop, after the node);
6. enforcement of one point: the relaxation solution when one is valid and its objective exceeds the LP value (or the node has no LP), else the LP solution, else the pseudo solution. Handlers are asked in decreasing enforcement priority: a program handler above -2000000 is asked before `sea_psd`; SCIP's integrality handler sits at 0 (a handler above 0 also sees fractional integers), SCIP's linear handler at -1000000. The first handler that cuts the node off, adds a constraint, reduces a domain, separates or branches ends the enforcement, and the node is processed again or split. INFEASIBLE passes on, and later handlers get `solinfeasible = True` (`sea_psd` then returns FEASIBLE without adding candidates). For a relaxation solution with fractional integers the integrality handler branches itself, through the branching rules' `branchexecext`;
7. branching when the point is still infeasible: on the LP candidates (fractional integers) when there are any, else on the external candidates (those of `sea_psd`), else on the pseudo candidates (unfixed integers). Branching rules are asked in decreasing priority with `branchexeclp`, `branchexecext` or `branchexecps`; a rule that returns DIDNOTRUN passes on to the next, and SCIP's own rules decide last (its pscost rule takes external candidates).
A node whose lower bound reaches the incumbent value is pruned. The final dual bound is the smallest lower bound over the open nodes.

## Validity is the program's responsibility

SCIP trusts every cut, added constraint, relaxator bound, cutoff and domain reduction. Each must be valid: a global cut or constraint for every feasible solution of the instance, a node bound, cutoff or reduction for every feasible solution in that node. An invalid one can prune the optimum or make SCIP report a wrong bound or a wrong "optimal". After the solve the parent process verifies the result: the problem fingerprint (variables, objective and rows unchanged; added variables with objective 0), the protocol parameters, the incumbent re-checked against the instance file (bounds, integrality, rows, PSD with lam_min >= -1e-4), its objective recomputed, and the dual bound against the incumbent and against bounds known for the instance. An instance that fails counts as no result (an infinite gap), and its feedback names what failed in a fixed sentence; the program stays eligible.

## Time

SCIP's `limits/time` is T during `register` (`rt.T` is the same number) and is set right before the solve to T minus a 5 s reserve minus the setup time (parsing, model build, `register`). Inside a callback the time left is `model.getParam("limits/time") - model.getSolvingTime()`. SCIP checks its limit between its own steps; nothing interrupts a callback. The parent kills the process at T + 5 s: a run killed there has no result for that instance (an infinite gap; the program stays eligible).

## Failures

Fatal for the whole evaluation (the program is rejected and goes to the debugger with the failure class, the message and the traceback): a syntax error or a module without `register(model, inst, rt)`; an exception while the module is imported (for example `import gurobipy`); a Branchrule subclass that does not define all three of `branchexeclp`, `branchexecext` and `branchexecps`; an exception in `register`; `register` leaving stage PROBLEM, changing the problem or naming a plugin `sea_*`; a Python exception in ANY callback, a callback returning None or a result code SCIP does not allow there, or SCIP stopping with an error caused by a plugin; a process that dies without a report.

## Pitfalls

- An exception in a callback ends the solve; SCIP itself only says "unspecified error" (the runtime keeps the traceback).
- Given a malformed sparse matrix (a row index outside the matrix, a column pointer beyond the stored entries), the Rust code of `clarabel.DefaultSolver` panics and Python raises `pyo3_runtime.PanicException`, which derives from `BaseException` (not from `Exception`) and whose module `pyo3_runtime` cannot be imported, so `except Exception` around the call does not catch it and the callback exception ends the evaluation (inconsistent dimensions of P, q, A, b and the cones raise an ordinary `Exception` "Bad input data").
- `setSolVal` on a variable that presolve fixed raises when the value differs from the fixed one.
- A program Conshdlr must define `conscheck`, `consenfolp`, `consenforelax`, `consenfops` and `conslock` (the base versions raise; `consenforelax` is called whenever SCIP enforces a relaxation solution, for example after `rt.sdp.install` of an optimal answer). With `needscons=True` its callbacks run only once it owns a constraint (`createCons` + `addPyCons`). With `needscons=False` `conslock` is called only once, with constraint None, and presolve may fix the handler's variables against it.
- A Branchrule needs all three exec methods (the missing ones raise when SCIP calls them).
- `rt.sdp.install` works only in the `relaxexec` that called `rt.sdp.solve`, before anything changed; a result kept for later is refused (DIDNOTRUN).
- An LP without rows that bound the objective (for example a free objective variable bounded only through a PSD block) is unbounded: the LP gives no bound, and the run can end with status unbounded and no dual bound although a relaxator solved the nodes.
- A relaxator's "lowerbound" is a value of SCIP's transformed objective: (c^T y + d) - `model.getObjoffset(True)` - `model.getObjoffset(False)`, where `getObjoffset(True)` is `inst.d` and `getObjoffset(False)` is the objective contribution of the variables presolve fixed or aggregated (`misc/scaleobj` is pinned FALSE, so no scale factor enters); `rt.sdp.solve` returns its bound in this unit.
- `getSolVal(None, v)` and the LP getters work only during the solve, not in `register`.
- Bound changes and branching (`tightenVarLb`, `tightenVarUb`, `branchVar`, `branchVarVal`) act on the transformed problem: pass `model.getTransformedVar(inst.y[i])` (the variables of `getLPBranchCands` and `getVars(transformed=True)` already are transformed).
- A handler that returns INFEASIBLE without acting leaves the branching to SCIP; when nothing can be branched on (no fractional or unfixed integer, no external candidate) SCIP stops with an error (fatal). `sea_psd` itself never does this: with nothing to branch on it cuts the node off.
- When the program's own enforcement of a violated PSD block stops acting (for example because it returns FEASIBLE or DIDNOTRUN on a violated point), the point is left to `sea_psd`, which can only offer the unfixed variables of the block for branching, continuous ones included. On an unbounded continuous variable SCIP then starts spatial branching (its log says "Starting spatial branch-and-bound on unbounded variable ... cannot guarantee finite termination") and the run usually ends with the fatal "SCIP: error in LP solver" (unresolved numerical troubles in the LP).


# Runtime semantics

Plan steps and time. The program runs inside one SCIP solve per instance with a limit of T = T (600 s in a real `coral eval`, 60 s in `coral eval --tune`) seconds from
process launch. SCIP stops at T minus a 5 second reserve minus the setup time; the process is killed at T + 5 s, and
a run killed there has no result for that instance (an infinite gap; the program stays eligible).

There are no phases. Every plugin the program includes is active for the whole solve and is called whenever SCIP reaches
it (by its kind, priority, frequency and timing). A step does not open, close or report, and the order of the plan steps
is a listing, not a schedule.

A plan step is one component of the program: the plugins, constraints, variables and parameter settings that realise
it. A step may own its own plugins; plugins of different steps, several relaxators and several handlers included,
coexist in the same solve. Its `Step type` and `Estimated running time` state how much of the shared solve time the
step's own code (its part of `register` and all of its callback calls) may consume. The budget is a fraction of T, never
a number of seconds: `Estimated running time: 0.10 T` lets the step's code spend 0.10 x T seconds in total, whatever T
is. Conversion: seconds = fraction x T and fraction = seconds / T; the feedback states measured times in seconds with
the fraction of T in parentheses. The code reads T as `rt.T` and the time left in a callback as
`model.getParam("limits/time") - model.getSolvingTime()`, derives every allowance from them and never hard-codes seconds.

1. Complete-algorithm step: finite work with a scale-derived stopping rule that runs a fixed number of times, for
example once in `register` or only at the root. The fraction is its natural cost `C`, which you predict but do not
choose.
2. Budget-controlled step: work repeated in callbacks during the search (per LP round, per node, per call). The fraction
is one shared budget `B` that caps the total time this step's code spends over the whole solve; all its calls share that
`B`. The step keeps its own account: it measures each of its calls (for example `time.monotonic()` at entry and at
exit) and adds them up; once `B` x T is spent its callbacks return without action (DIDNOTRUN). A capability component
(tag `kind: solver`) is always a Budget-controlled step. `B` is a share of time.
3. Hybrid step: an unconditional complete part `C` plus repeated work under one shared `B`; `Reason` states how the
estimate splits into `C + B`.

Nothing interrupts a call: there are no per-call budgets. Each call bounds its own work and gives every solve a time
limit no larger than the step's remaining budget and the time left; a callback still running at T + 5 s loses the
instance.

The plan's last step may state `remaining time` in place of a number: its calls are limited only by the time left in
the solve, not by a budget of its own. The sum of the numeric estimates must not exceed 1 T. SCIP's own work
(presolve, LP solves and separation rounds, branching, the PSD check of `sea_psd`) runs in the same time. A step estimated at `0 T` is
dropped: the program registers nothing for it and keeps only its comment block.


# Output

The program is one Python module that defines `register(model, inst, rt)` and includes its plugins there. It does not create SCIP models, run the solve, write solution files or print results: the runtime runs SCIP once per instance (T = T (600 s in a real `coral eval`, 60 s in `coral eval --tune`) s, single-threaded), takes the incumbent and the global dual bound of SCIP's final report, verifies both against the instance afterwards and writes the report itself. A solution counts only if it is feasible for the instance; a bound counts only if it is valid.

There are no per-step reports. Anything the program prints goes to a log file of the run that is never read or scored.
