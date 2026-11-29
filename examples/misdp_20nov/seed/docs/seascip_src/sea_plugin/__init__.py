"""sea_plugin: what a stock PySCIPOpt model needs to solve the evolved problems (MISDP, in CBF files) with the plugins of a program.

Imports only the standard library, numpy, scipy and pyscipopt; nothing of the evolution framework.  This module itself imports nothing, so that the
framework and the SDP worker's parent can read its names without loading numpy: ``TOL`` is the one tolerance of the plugin (feasibility of a point,
the PSD test of the handler, the exact acceptance ``misdp.primal_certificate``); ``THREAD_VARS`` are the variables that fix the BLAS thread count; ``FRAMEWORK`` are the top-level modules of the evolution framework; ``LEAN_ENV``,
``LEAN_READ_ENV``, ``LEAN_EXPECT_ENV`` and ``LEAN_EXPECT_FIELDS`` are the names under which a frozen Lean individual travels to a run.

  __main__.py       ``python -m sea_plugin``: solve one instance with a program and print one JSON line
  plugin.py         ``Plugin``, the handle ``include`` returns: builds the problem when the instance is read, makes ``rt``, calls the program's ``register``
  problem_types.py  the problem types: the descriptor interface, ``get`` and ``load``, the digest of an original problem
  services.py       ``rt``: the services a program calls (``point``, ``submit``, ``extern_cands`` and those of the type: ``psd``, ``sdp``, ``lean``)
  libscip.py        the few libscip calls PySCIPOpt lacks
  native_problem.py the type ``native``: any file SCIP reads itself
  misdp/            the type ``misdp`` (CBF files): ``problem_descriptor`` (the descriptor and the SCIP reader), ``cbf`` (the parser), ``model`` (the read-only instance, the SCIP
                    model, the fingerprint), ``psd_checks`` (PSD legality) and ``psd_handler`` (the constraint handler ``sea_psd`` and a program's cuts as rows), ``primal_certificate`` (the
                    exact acceptance of a point), ``lean_bridge`` (``rt.lean``), ``lean_noop`` (``rt.lean`` of a run without a Lean individual: it loads nothing of ``lean/``),
                    ``sdp/`` (the node SDP: ``node_relaxation``, ``relaxation_protocol``, ``worker``, ``sdpi``, ``seasdpi/``)
  lean/             the Lean side of a frozen individual: ``kernel_identity`` (the kernel id), ``process`` (the sandboxed Lean process), ``frozen_individual`` (the checks of a frozen
                    directory), ``instance_text`` (the exact text Lean reads), ``float_cut_row`` (a proved cut as a float row)
"""

TOL = 1e-4          # the one tolerance: every check that accepts a solution or a solver's answer reads it or follows numerics/feastol
THREAD_VARS = ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS")     # the variables that fix the BLAS thread count (read when numpy loads)
FRAMEWORK = ("common", "s01_frontend", "s02_solver", "s03_evolve", "llm", "evaluate", "main")           # the top-level modules of the evolution framework: the plugin loads none of them, a program may import none

# the names a frozen Lean individual travels under (the framework passes them to a run, the plugin reads them)
LEAN_ENV = "SEA_LEAN_INDIVIDUAL"            # the directory of the frozen individual
LEAN_READ_ENV = "SEA_READ_DIRS"             # more directories (``os.pathsep``-separated) that the plugin may read for a run under a guard: the Lean project, the toolchain
LEAN_EXPECT_ENV = "SEA_LEAN_EXPECT"         # the identity the run recorded (JSON, the fields below): the bridge checks the directory against it before it starts Lean
LEAN_EXPECT_FIELDS = ("manifest_sha", "regen_sha", "kernel_id")


def include(model, program=None, *, problem: str = "misdp", lean=None, spawn=None, legality: bool = True):
    """Make ``model`` (a PySCIPOpt ``Model``, nothing read yet) solve problems of the type ``problem`` with the plugins of ``program``::

        from pyscipopt import Model
        import sea_plugin
        model = Model(); sea_plugin.include(model, "program.py"); model.readProblem("x.cbf"); model.optimize()

    ``program``: None (the legality handler only), the path of a Python file with ``register(model, inst, rt)``, or an object with that method.
    ``lean``: the directory of a frozen Lean individual (default: the environment variable ``SEA_LEAN_INDIVIDUAL``); ``rt.lean`` answers
    ``available()`` -> ``(False, why)`` if there is none.  ``spawn``: a context manager the plugin enters around starting its helper process.
    ``legality=False`` leaves out the handler of the PSD blocks (stock SCIP on the rest: the ablation reference).  Sets what the problem needs
    (``numerics/feastol`` = ``TOL``, the type's ``SETTINGS``); everything else, ``limits/time`` and the seed included, is the caller's.
    Returns the handle (``Plugin``); ``close()`` it after the solve to stop the SDP worker."""
    from sea_plugin.plugin import Plugin
    return Plugin(model, program, problem, lean, spawn, legality)
