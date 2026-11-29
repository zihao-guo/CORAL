"""s02_solver: runs one program on one instance of a problem type inside SCIP and verifies the result (docs/SOLVER.md).

The runtime only DEFINES (the problem, what a legal solution is, the protocol) and VERIFIES (the report and the parent-side
checks); every algorithmic choice belongs to the program.  What is specific to a problem type is one module of ``instance/``.

  instance/    the problem types: ``get``, ``Attached``, ``misdp`` (with MISDP's model builder, fingerprint and read-only data) and
               ``native`` (any file SCIP reads)
  constraint/  MISDP: the PSD legality test and the ``sea_psd`` constraint handler (check, enforcement by branching, locks)
  lb/          MISDP: services for lower bounds: node SDP (DSDP worker, solve, install), eigenvector cuts
  ub/          service for upper bounds: point submission
  run/         the subprocess entry, the protocol, program loading, the ``rt`` services, ``capi`` (libscip calls PySCIPOpt lacks)
  report/      trajectory, statistics, parent-side verification, the flat instance record
  launch/      pinned subprocess with limits, one instance from the parent
"""

# One thread per run: set in the sandbox's child environment and again by the entry before numpy loads its BLAS.
THREAD_VARS = ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS")
