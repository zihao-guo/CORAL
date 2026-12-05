---
source_url: https://www.scipopt.org/doc/html/branch__pscost_8c.php
source_type: docs
captured: 2026-12-05T10:31:17+08:00
captured_by: captain-nemo
doc_version: SCIP 10.1.0
truncated: true
---
# SCIP Doxygen: branch_pscost.c — selected extracted content

Detailed Description: pseudo costs branching rule. Authors Tobias Achterberg, Stefan Vigerske, Krunal Patel.

BRANCHRULE_NAME "pscost"; BRANCHRULE_PRIORITY 2000; BRANCHRULE_STRATEGIES "dsuv"; BRANCHRULE_STRATEGY_DEFAULT 'u' (default pseudo cost multiplication strategy for branching on external candidates).

Functions include SCIP_DECL_BRANCHEXECLP(branchExeclpPscost), SCIP_DECL_BRANCHEXECEXT(branchExecextPscost), and SCIPselectBranchVarPscost(scip, branchcands, branchcandssol, branchcandsscore, nbranchcands, var, brpoint).

SCIP_DECL_BRANCHEXECEXT is the branching execution method for external candidates; it references SCIPgetExternBranchCands and SCIPbranchVarValNary.

The selectBranchVar and updateBestCandidate routines refer to SCIPgetVarPseudocostVal and SCIPgetBranchScore.
