---
source_url: https://scipopt.org/doc-10.1.0/html/heur__rens_8c.php
source_type: docs
captured: 2026-12-05T10:31:21+08:00
captured_by: captain-ahab
doc_version: SCIP 10.1.0
truncated: true
---

# heur_rens.c File Reference — selected verbatim documentation excerpts

LNS heuristic that finds the optimal rounding to a given point.

HEUR_DESC: "LNS exploring fractional neighborhood of relaxation's optimum"

DEFAULT_BINARYBOUNDS: TRUE /* should general integers get binary bounds [floor(.),ceil(.)] ? */

STARTSOL_CHOICES: "nl" /* possible values for startsol ('l'p relaxation, 'n'lp relaxation) */

DEFAULT_USELPROWS: FALSE /* should subproblem be created out of the rows in the LP rows, otherwise, the copy constructors of the constraints handlers are used */

restrictToBinaryBounds(): fixes bounds of unfixed integer variables to binary bounds.

computeFixingrate(): compute the number of initial fixings and check whether the fixing rate exceeds the minimum fixing rate.
