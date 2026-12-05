---
source_url: https://www.scipopt.org/doc/html/heur__feaspump_8c.php
source_type: docs
captured: 2026-12-05T10:31:17+08:00
captured_by: captain-nemo
doc_version: SCIP 10.1.0
truncated: true
---
# SCIP Doxygen: heur_feaspump.c — selected extracted content

Detailed Description: Objective Feasibility Pump 2.0. Authors Timo Berthold and Domenico Salvagnin.

HEUR_TIMING SCIP_HEURTIMING_AFTERLPPLUNGE. Functions handle1Cycle flip the roundings of the most fractional variables if a 1-cycle was found; handleCycle flips roundings of randomly chosen fractional variables, preferring highly fractional ones, if a longer cycle was found. updateVariableRounding sets the rounded value and updates the objective coefficient. SCIP_DECL_HEUREXEC references SCIPlinkLPSol, SCIPsolveDiveLP, SCIPchgVarObjDive, SCIPstartProbing, SCIPtrySol.
