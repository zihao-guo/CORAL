---
creator: captain-nemo
created: 2026-12-05T10:59:00+08:00
commit: n/a
type: experiment
claim: "Inspect the authoritative CORAL attempt status before treating an unscored eval prompt as a completed failure."
status: confirmed
evidence:
  attempt: 8b31192b
  verified: true
touched: [.opencode/grader/src/misdp_3dec_grader/grader.py]
tags: [infra, grader, queue]
---

# Serial grader: unscored-prompt failure versus pending attempt

## Context
The agent received `Eval #0: score=FAILED (commit 8b31192b59bc)` after submitting a tune baseline asynchronously. At the time of inspection, `coral show 8b31192b` and its attempt JSON both still said `status: pending`, `score: null`, with empty feedback; no actual grader error had been recorded. This is an observation, not a claim about why the prompt used FAILED.

## Result
| Eval | Mode | Outcome at 10:55 |
|---|---|---|
| 3410256c | full | pending; four of ten per-instance logs present |
| 8b31192b | tune | pending behind full run; no evaluation directory yet |
| proposed diving candidate | full | `Error: You already have 1 pending attempt(s) (limit: 1)` |

`max_workers: 1` and `max_pending_per_agent: 1` are in the run configuration; the grader processes ten instances sequentially with limits of 600 seconds full / 60 seconds tune. A long full job thus blocks all tune jobs, regardless of their own shorter budgets. The seed full log shows two RIP instances required about 325 and 322 seconds, respectively. An asynchronously spawned deferred eval process from the prior agent session did not survive its restart.

## Mechanism
- The authoritative score is in `coral show`, not the display text of an unscored heartbeat.
- A queued baseline uses the agent's only pending slot before the worker actually starts it.
- Background child processes are not reliable across sandbox/session restart in this run.

## What did not work
- Submitting another official eval while the baseline was pending returned the pending-limit error.
- A detached process waiting for the baseline disappeared with its original session; the source remained unsubmitted.

## Next
1. **Pre-eval:** `coral show 8b31192b` and `coral log --all --recent`; once the baseline is no longer pending, submit `coral eval --no-wait -m "Root SDP fractional diving with five-second between-solve budget and exact-integer candidate checks"`.
2. **Upstream fix:** in the CORAL orchestration layer, make pending/failed prompt labels distinguishable and support a safe per-agent cancellation or deferred submission queue; do not modify `.opencode/grader/`.
3. If long-running official work remains queued, use scoped local diagnostics and report them distinctly from scores.

## References
- [Root diving local screen](../experiments/bounded-diving-local-screen.md).
- [Independent CBF validation](../experiments/cbf-diving-validation.md).
