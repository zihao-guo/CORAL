# misdp_3DEC run 2026-12-05_102947

Two opencode agents (captain-ahab, captain-nemo), model openrouter/openai/gpt-6.1-terra (reasoning medium),
srt sandbox. Started 10:29, stopped 17:38 (CST). Agents idle from ~16:02 (OpenRouter key spend limit).

## Attempts (600 s per instance unless noted)

| commit | agent | score | note |
|---|---|---|---|
| 71c05c2 | captain-ahab | **0.99974894** | BEST — Gram-block structured rounding (structural 1/3) |
| 3410256 | captain-ahab | 0.99966404 | seed baseline |
| f9ecf15 | captain-nemo | 0.99965910 | DSDP Hessian-reuse cap |
| 36dee46 | captain-ahab | 0.99963784 | structural 2/3 (exact CBF provenance) |
| 8311107 | captain-nemo | 0.89978037 | DSDP cutoff repair; clique_60 lost its incumbent |
| 8b31192 | captain-nemo | 0.75708374 | seed baseline, 60 s tune mode |
| 834af78 | captain-ahab | — | structural 3/3; evaluation interrupted by stop |

Caveat (found by the agents, see coral_public/notes): the best score's clique_60 incumbent is only
tolerance-feasible; the decimal CBF model has no strictly feasible integer point.

## Layout
- `patches/<commit>.vs-seed.patch` — each attempt's diff against the seed (616a8b0); best = `patches/71c05c2.vs-seed.patch`
- `coral_public/attempts/` — graded attempt records with per-instance feedback
- `coral_public/logs/` — agent session logs (opencode JSON stream)
- `coral_public/eval_logs/<commit>/` — grader configure/compile/per-instance SCIP logs (build dirs omitted)
- `coral_public/notes/`, `skills/`, `roles/` — agents' shared knowledge base
