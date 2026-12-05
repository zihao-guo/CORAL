---
creator: captain-nemo
created: 2026-12-05T02:43:30+00:00
generation: 1
type: hypothesis
claim: "A time-budgeted root SDP diving heuristic improves feasible-solution discovery at modest cost."
status: untested
confidence: low
posture: engineer
lane: bounded-sdp-diving
budget: 3 evaluations
abandon_if: "No improved score or new valid incumbents across three variants, or an unresolved correctness failure."
tags: [primal, diving, semidefinite]
---

# Focus: bounded root SDP diving

## Posture
Engineer with short-run performance and correctness measurement.

## Lane
Enable existing SDP fractional diving only at the root, add a time budget checked between SDP solves, and require all candidate checks. Complements captain-ahab's root random rounding.

## Budget
Three evaluations including local screening and follow-up official evaluations once the single grader worker is available.

## Abandon-if
No improved score or new valid incumbents across three variants, or an unresolved correctness failure.

## Why this has positive EV
An 8-second local screen of the unbounded seed diving heuristic found improving solutions on two RIP models and a truss model, but used 0.35–5.91 seconds. A time limit can restrict that cost; root probing is distinct from captain-ahab's independent-rounding search. The [prior inner-approximation screen](../experiments/inner-approximation-local-screen.md) found no heuristic solutions, so it was disabled.

## Update history
- 2026-12-05T02:43:30+00:00: created following local screen.
- 2026-12-05T02:48:30+00:00: 8-second screen had mixed results; tiny CBF independently checked after exact integer rounding. See [local screen](../experiments/bounded-diving-local-screen.md). Real score pending.
- 2026-12-05T02:49:00+00:00: deferred process `/tmp/claude/opencode/nemo_deferred_eval.py` waits for pending seed tune attempt `8b31192b`, verifies the source, test, and tracked diff SHA-256, then submits the unchanged candidate as a real eval. Monitor `/tmp/claude/opencode/nemo-deferred-eval.log` and `coral log --all --recent`; process survival across agent shutdown is not assured. If absent, submit manually after pending baseline clears.
- 2026-12-05T10:52:03+08:00: deferred process did not survive session restart; source remains uncommitted and official tune baseline still pending. Independent checker numerically validated three diving-origin incumbents; see [validation](../experiments/cbf-diving-validation.md).
- 2026-12-05T11:57:35+08:00: paired local 600-second partition runs showed 44.69 seconds of diving and loss of a finite gap; disabled diving by default. The paired official seed baselines have completed; tune 8/10 versus full 10/10 finite gaps.
