"""Version labels and the minimal changelog (DESIGN 10, QA round 2). Labels only: nothing here affects the search.

A task's "SEA-SCIP vX.Y" is the archive-best program. The label changes whenever the archive-best changes: X goes up
(and Y resets to 0) when the list of step strategies changes, otherwise Y goes up. The base is stock SCIP 10.0.3 (v0.0).
"""
from __future__ import annotations

import json
import os

BASE_LABEL = "SEA-SCIP v0.0"


def label(x: int, y: int) -> str:
    return f"SEA-SCIP v{x}.{y}"


class VersionTracker:
    """Tracks the archive-best program of one task. `update` returns a new label or None when nothing changed."""

    def __init__(self):
        self.x, self.y = 0, 0
        self.pid: str | None = None
        self.F: float | None = None
        self.strategies: tuple = ()
        self.history: list[dict] = [{"label": BASE_LABEL, "pid": None, "F": None, "strategies": [], "parent_label": None}]

    @property
    def label(self) -> str:
        return label(self.x, self.y)

    def update(self, pid: str, F: float, strategies) -> str | None:
        """Call whenever the archive-best may have changed. A program is the new best only if pid differs from the
        current best and F is strictly higher (the archive-best rule of HeurEvo); otherwise there is no new version."""
        strategies = tuple(strategies)
        if pid == self.pid or (self.F is not None and not F > self.F):
            return None
        parent = self.label
        if strategies != self.strategies:
            self.x, self.y = self.x + 1, 0
        else:
            self.y += 1
        self.pid, self.F, self.strategies = pid, F, strategies
        self.history.append({"label": self.label, "pid": pid, "F": F, "strategies": list(strategies),
                             "parent_label": parent})
        return self.label

    def to_dict(self) -> dict:
        return {"x": self.x, "y": self.y, "pid": self.pid, "F": self.F, "strategies": list(self.strategies),
                "history": self.history}

    @classmethod
    def from_dict(cls, d: dict) -> "VersionTracker":
        t = cls()
        t.x, t.y, t.pid, t.F = d["x"], d["y"], d["pid"], d["F"]
        t.strategies = tuple(d["strategies"])
        t.history = list(d["history"])
        return t


def changelog_entry(new: dict, old: dict | None, *, new_label: str, old_label: str | None = None,
                    change_summary: str = "") -> dict:
    """One evidence record per change of the global best (QA round 2: minimal, no further automation).

    `new` / `old`: {"pid", "objectives": {instance: train objective or None}}; `old` None means stock SCIP."""
    return {"version": new_label, "comparison_version": old_label or BASE_LABEL, "pid": new.get("pid"),
            "parent_pid": (old or {}).get("pid"), "change_summary": change_summary,
            "train_objectives_before": (old or {}).get("objectives"), "train_objectives_after": new.get("objectives")}


def per_instance_effect(before: dict | None, after: dict | None, before_min: dict | None = None,
                        after_min: dict | None = None) -> dict:
    """{instance: {before, after, delta, better}} from train objectives (None = no feasible solution).  ``before`` / ``after`` are
    the objectives in the instance's ORIGINAL sense (shown as they are, ``delta`` = after - before); ``before_min`` / ``after_min``
    are the same values in minimisation space (default: the objectives themselves) and decide ``better`` (smaller is better)."""
    bm, am = (before if before_min is None else before_min) or {}, (after if after_min is None else after_min) or {}
    out = {}
    for n in sorted(set(before or {}) | set(after or {})):
        b, a = (before or {}).get(n), (after or {}).get(n)
        bz, az = bm.get(n), am.get(n)
        out[n] = {"before": b, "after": a, "delta": None if a is None or b is None else a - b,
                  "better": bool(az is not None and (bz is None or az < bz))}
    return out


def note_index(run_dir: str) -> dict:
    """release-note id -> {title, expected_effect, measurement} from the stored analysis events of a run."""
    idx: dict = {}
    base = os.path.join(run_dir, "analysis")
    if not os.path.isdir(base):
        return idx
    for ev in sorted(os.listdir(base)):
        p = os.path.join(base, ev, "result.json")
        try:
            with open(p, encoding="utf-8") as f:
                res = json.load(f)
        except (OSError, ValueError):
            continue
        for pr in res.get("proposals") or []:
            idx[pr.get("id")] = {"title": pr.get("title"), "expected_effect": pr.get("expected_effect"),
                                 "measurement": pr.get("measurement")}
    return idx


def hypothesis_records(new_notes, old_notes, index: dict, delta_F: float | None) -> list[dict]:
    """One record per release note that separates the two versions (DESIGN 10): `supported` / `not_supported` only
    when that single note is the only difference and F was measured on both versions; otherwise `undetermined`
    (the measured dF is still attached to every record, as a measurement, not as attribution)."""
    added = sorted(set(new_notes or []) - set(old_notes or []))
    out = []
    for nid in added:
        note = index.get(nid) or {}
        ee = note.get("expected_effect") or {}
        text = ", ".join(str(ee.get(k)) for k in ("metric", "direction", "magnitude") if ee.get(k)) if isinstance(ee, dict) else str(ee)
        if len(added) == 1 and delta_F is not None:
            status = "supported" if delta_F > 0 else "not_supported"
            basis = f"only this note separates the versions; measured dF = {delta_F:+.6f}"
        elif delta_F is None:
            status, basis = "undetermined", "no earlier program with a measured F to compare with"
        else:
            status = "undetermined"
            basis = f"{len(added)} notes separate the versions; measured dF = {delta_F:+.6f} cannot be attributed"
        out.append({"note_id": nid, "title": note.get("title"), "expected_effect": text,
                    "measurement": note.get("measurement"), "status": status, "basis": basis,
                    "measured_delta_F": delta_F})
    return out


class Changelog:
    """Append-only list of entries stored as JSON (res/<ts>/<TASK>/changelog.json)."""

    def __init__(self, path: str):
        self.path = path
        self.entries: list[dict] = []
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                self.entries = json.load(f)

    def append(self, entry: dict) -> None:
        self.entries.append(entry)
        os.makedirs(os.path.dirname(os.path.abspath(self.path)), exist_ok=True)
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.entries, f, indent=1)
        os.replace(tmp, self.path)
