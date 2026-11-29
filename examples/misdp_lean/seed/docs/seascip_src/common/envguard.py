"""Evaluation-environment guard shared by resume and the standalone evaluation (DESIGN 8)."""
from __future__ import annotations

from common import artifacts

import os
import time

from .state import atomic_write_json, read_json


def _root(cfg):
    return (((getattr(cfg, "seascip", None) or {}).get("runtime") or {}).get("data_root")) or None


def env_record(cfg) -> dict:
    """The content of env_fingerprint.json: the evaluation environment (what cache keys use) plus the capability identity."""
    from s03_evolve.ub.identity import capability_digest, env_components, env_fingerprint
    root = _root(cfg)
    return {"fingerprint": env_fingerprint(root), "components": env_components(root), "overrides": [],
            "capability_digest": capability_digest()}


def check_run_env(run_dir: str, cfg) -> None:
    """Refuse to continue a run (resume, or evaluation of a finished run) under a different evaluation environment (stored
    results would silently mix); an explicit cfg.seascip['allow_env_change'] overrides and is recorded in env_fingerprint.json
    and RUN_INFO.md.  A run that predates the guard gets its fingerprint written."""
    from s03_evolve.ub.identity import capability_digest, check_research_inputs, env_components, env_fingerprint
    path = artifacts.path(run_dir, "env_fingerprint.json")
    rc0 = read_json(artifacts.path(run_dir, "run_config.json"))
    check_research_inputs(run_dir, ((rc0 or {}).get("seascip") or {}).get("research_inputs"), cfg)   # run identity: not overridable
    stored = read_json(path)
    if stored is None:
        atomic_write_json(path, env_record(cfg))
        return
    root = _root(cfg)
    now, fp_now = env_components(root), env_fingerprint(root)
    if stored.get("fingerprint") == fp_now:
        return
    diff = sorted(k for k in set(now) | set(stored["components"]) if now.get(k) != stored["components"].get(k))
    detail = ", ".join(f"{k}: {stored['components'].get(k)} -> {now.get(k)}" for k in diff)
    if not (cfg.seascip or {}).get("allow_env_change"):
        raise RuntimeError(f"refusing to continue {run_dir}: the evaluation environment changed since the run "
                           f"started ({detail}). Restore it, or pass --allow-env-change to continue anyway "
                           "(recorded in RUN_INFO.md).")
    stored.setdefault("overrides", []).append({"at": time.time(), "changed": detail, "fingerprint_now": fp_now})
    stored.update(fingerprint=fp_now, components=now, capability_digest=capability_digest())   # the continued run's identity
    atomic_write_json(path, stored)
    info = os.path.join(os.path.dirname(run_dir), "RUN_INFO.md")
    try:
        with open(info, "a", encoding="utf-8") as f:
            f.write(f"\n- {time.strftime('%Y-%m-%d %H:%M:%S')} continued {os.path.basename(run_dir)} with "
                    f"--allow-env-change; changed: {detail}\n")
    except OSError:
        pass
