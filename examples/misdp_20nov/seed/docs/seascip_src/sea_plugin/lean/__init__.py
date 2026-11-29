"""The Lean side of the solver plugin: proved cuts of a frozen Lean individual, brought to a solver (stdlib and numpy only).  The instance text and
the cuts are those of a MISDP: linear rows and PSD blocks.

``kernel_identity`` the identity of the trusted Lean project (the kernel id), its toolchain and the two exceptions; ``instance_text`` the exact text of numbers
and the instance text the Lean process reads; ``process`` the sandbox command and ``LeanProc``, one persistent Lean process; ``frozen_individual`` the checks of a
frozen individual that need no gate stage (``verify_gate``, ``frozen_ok``); ``float_cut_row`` an exact proved cut as a float row.
"""
