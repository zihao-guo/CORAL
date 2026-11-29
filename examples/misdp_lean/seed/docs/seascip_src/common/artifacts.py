"""Paths for the compact run layout, with read/write support for older runs."""
from __future__ import annotations

import os


_EVOLUTION = frozenset({"library", "plans", "programs", "changelog.json"})
_RUNTIME = frozenset({"state.json", "events.jsonl", "run_config.json", "env_fingerprint.json",
                      "llm_preflight.json", "llm_service_failure.json", "engine.log", "llm"})
_LEGACY = _EVOLUTION | _RUNTIME | {"research", "evaluate"}


def init_layout(run_dir: str) -> None:
    """Initialize a compact layout only for a new run; never migrate an existing run."""
    runtime = os.path.join(run_dir, ".runtime")
    if os.path.isdir(runtime):
        return
    if any(os.path.exists(os.path.join(run_dir, item)) for item in _LEGACY):
        return
    os.makedirs(runtime, exist_ok=True)


def path(run_dir: str, name: str, *parts: str) -> str:
    """Return an artifact path; old runs continue to use their original paths."""
    if os.path.isdir(os.path.join(run_dir, ".runtime")):
        group = "evolution" if name in _EVOLUTION else ".runtime" if name in _RUNTIME else ""
        return os.path.join(run_dir, group, name, *parts)
    return os.path.join(run_dir, name, *parts)
