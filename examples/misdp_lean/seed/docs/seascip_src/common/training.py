"""Freeze and validate a training-only instance panel for evolution."""
from __future__ import annotations

import hashlib
import json
import os


def choose(available: list, names: list) -> list:
    """Return named training instances in panel order; reject duplicates or non-training instances."""
    if not isinstance(names, list) or not names or any(not isinstance(n, str) or not n for n in names):
        raise ValueError("evolution subset must contain a nonempty list of instance IDs")
    if len(names) != len(set(names)):
        raise ValueError("evolution subset contains duplicate instance IDs")
    by_name = dict(available)
    missing = [n for n in names if n not in by_name]
    if missing:
        raise ValueError(f"evolution subset contains instances outside the selected training split: {missing[:3]}")
    return [(n, by_name[n]) for n in names]


def load(path: str, available: list) -> dict:
    """Validate a manifest, recording its bytes and frozen instance IDs for the run."""
    try:
        with open(path, "rb") as f:
            raw = f.read()
        doc = json.loads(raw)
        if not isinstance(doc, dict) or doc.get("schema") != "seascip.evolution_train_subset/1":
            raise ValueError("expected schema seascip.evolution_train_subset/1")
        rows = doc.get("instances")
        if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
            raise ValueError("instances must be a list of objects")
        names = [row.get("id") for row in rows]
        choose(available, names)
    except (OSError, UnicodeError, ValueError) as e:
        raise ValueError(f"invalid evolution subset {path}: {e}") from e
    return {"source": os.path.abspath(path), "sha256": hashlib.sha256(raw).hexdigest(), "instances": names}
