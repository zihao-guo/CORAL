# MISDP from full SCIP-SDP

`seed/` is the complete local SCIP-SDP 4.4.0 release, copied from
`/home/zguo/Coding/P5_EvoScip/solver/SCIP-SDP`. The candidate is compiled
with the native SCIP-SDP plugins and the DSDP backend, not an empty PySCIPOpt
plugin or the LP-only SEA-SCIP base. Dependencies and the benchmark paths are
configured in `task.yaml` and need to exist on the evaluation machine.

The grader scores the solver's reported primal and dual bounds; it does not
independently validate solutions or prove bounds. Do not treat its score as a
correctness certificate. Run independent solution and bound checks before
trusting or deploying an optimized candidate.
