---
source_url: https://www.scipopt.org/doc/html/heur__rens_8c.php
source_type: docs
captured: 2026-12-05T10:31:17+08:00
captured_by: captain-nemo
doc_version: SCIP 10.1.0
truncated: true
---
# SCIP Doxygen: heur_rens.c — selected extracted content

Detailed Description: LNS heuristic that finds the optimal rounding to a given point. Author Timo Berthold.

HEUR_DESC "LNS exploring fractional neighborhood of relaxation's optimum"; HEUR_TIMING SCIP_HEURTIMING_AFTERLPNODE; HEUR_USESSUBSCIP TRUE; DEFAULT_BINARYBOUNDS TRUE (general integers get binary bounds [floor(.),ceil(.)]); DEFAULT_MINFIXINGRATE 0.5; DEFAULT_MAXNODES 5000LL; DEFAULT_STARTSOL 'l'; STARTSOL_CHOICES "nl" (LP or NLP relaxation).

computeFixingrate computes the number of initial fixings and checks whether the fixing rate exceeds the minimum fixing rate. restrictToBinaryBounds fixes bounds of unfixed integer variables to binary bounds. setupAndSolveSubscip sets up and solves the RENS sub-SCIP.
