---
source_url: https://raw.githubusercontent.com/scipopt/SCIP-SDP/main/README.md
source_type: repo
captured: 2026-12-05T10:31:17+08:00
captured_by: captain-nemo
truncated: true
---
# SCIP-SDP README — selected extracted content

SCIP-SDP is a plugin for SCIP to solve mixed integer semidefinite programs (MISDPs), i.e., semidefinite programs (SDPs) in which some variables are required to be integral.

It combines the branch-and-bound framework of SCIP with interior-point SDP-solvers to solve MISDPs using either a nonlinear branch-and-bound approach or an outer-approximation-based cutting-plane approach using linear programs (LPs). In addition to providing a constraint handler for SDP-constraints and a relaxator to solve continuous SDP-relaxations using interior-point solvers, SCIP-SDP adds several heuristics and propagators to SCIP.

`misc/solvesdps`: Determines whether SDPs (1) or LPs (0) are solved. It depends on the instance which approach is faster.

Tolerances: `numerics/feastol` and `numerics/dualfeastol` (default 1e-5) are SCIP parameters that determine the feasibility tolerances. Note that the default is a bit weaker than the default SCIP parameter values (1e-6 and 1e-7, respectively). `relaxing/SDP/sdpsolverfeastol` and `relaxing/SDP/sdpsolvergaptol` (default 1e-5) determine the tolerances used for the SDP-solvers. For Mosek the feasibility tolerance is always tightened by 0.1, because this generated more reliable results. Depending on the instance, changing these parameters might have a dramatic effect on performance and correctness of the results (due to numerical issues).
