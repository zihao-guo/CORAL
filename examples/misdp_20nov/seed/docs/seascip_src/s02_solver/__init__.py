"""s02_solver: runs one program on one instance of a problem type inside SCIP and verifies the result.

The runtime only DEFINES (the problem, what a legal solution is, the protocol) and VERIFIES (the report and the parent-side
checks); every algorithmic choice belongs to the program.  The problem types and the services a program calls are in ``sea_plugin``.

  scip_protocol.py    the SCIP parameters every run pins, the check of them, the kill grace
  launch.py           the parent side: one instance in a pinned subprocess with limits, and the lock around starting it
  solve.py            the subprocess entry ``solve``: solves one instance, writes the report and the plugin statistics
  bound_trajectory.py the bounds trajectory (``bounds.jsonl``): the SCIP event handler that ``solve.run`` includes; loads pyscipopt, so ``solve`` imports it only inside ``run``
  program_guard.py    loading a program: the static checks and the misuse guard
  verify_result.py    the parent-side verification of a result
  normalize_result.py the flat record of a finished run and its failure class
"""
