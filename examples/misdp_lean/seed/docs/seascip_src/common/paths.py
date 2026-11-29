"""Path helpers: the repository, the result tree and the MISDP data tree."""
from __future__ import annotations

import os

SEA_ROOT = "/home/zguo/Coding/P5_EvoScip/SEA-SCIP"                   # this repository
# The checkout this module was imported from (a git worktree differs from SEA_ROOT); used for files that travel with the
# code, e.g. cfg/models.yaml.
REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CFG_DIR = os.path.join(REPO_ROOT, "cfg")
RES_ROOT = os.path.join(SEA_ROOT, "res")

# MISDP: the LEGACY data tree (CBF benchmark, splits.json, inventory.json, ablation.json; docs/M5_CAPABILITY.md D2, removed in 2fa55266, see git history).
# It is used only for runs whose run_config.json records `data_root: null`; a new run records `data.root` of cfg/hyperparameters.yaml or --data-root.
MISDP_ROOT = os.path.join(os.path.dirname(SEA_ROOT), "data", "misdp")

TASK = "MISDP"                                           # the one task; its name is the run sub-directory of a result tree
ALL_TASKS = (TASK,)


def timestamp() -> str:
    """Run-directory name, e.g. 20261001_010853."""
    import datetime
    return datetime.datetime.now().strftime("%Y%m%d_%H%M%S")


def run_root(ts: str | None = None) -> str:
    """SEA-SCIP/res/AAA/<timestamp>/: the directory that holds the MISDP run."""
    return os.path.join(RES_ROOT, "AAA", ts or timestamp())


def misdp_split_stems(doc: dict, split: str) -> list[str]:
    """The stems of a split of a parsed splits.json: train | val | test, or pilot_train (the pilot subset of the evolution split).  A
    tree without a `train` list has two sets (val, test): there `train` means `val` and `pilot_train` means the pilot `val` list."""
    two_sets = "train" not in doc
    if split == "pilot_train":
        return list(doc["pilot"]["val" if two_sets else "train"])
    if split not in ("train", "val", "test"):
        raise KeyError(f"unknown MISDP split {split!r}")
    return list(doc["val" if two_sets and split == "train" else split])


def misdp_instance_file(root: str, stem: str, info: dict) -> str:
    """The CBF file of an instance record of splits.json: <root>/<path> when the record has a `path`, else the legacy
    <root>/cbf/<family>/<stem>.cbf.  A `path` must be relative and, normalised (`..` resolved, symlinks not followed), must stay
    inside `root`; otherwise ValueError."""
    rel = info.get("path")
    if rel:
        if not isinstance(rel, str) or os.path.isabs(rel):
            raise ValueError(f"splits.json: the path of instance {stem!r} must be a relative path inside the data root, got {rel!r}")
        base = os.path.normpath(root)
        full = os.path.normpath(os.path.join(base, rel))
        if full == base or os.path.commonpath([base, full]) != base:
            raise ValueError(f"splits.json: the path of instance {stem!r} is not inside the data root {root!r}: {rel!r}")
        return os.path.join(root, rel)
    return os.path.join(root, "cbf", info["family"], f"{stem}.cbf")


def misdp_instance_dirs(split: str, root: str | None = None) -> list[tuple[str, str]]:
    """MISDP: [(family__stem, abs_cbf)] of a split of <root>/splits.json, in file order (`misdp_split_stems`: train | val | test,
    pilot_train).  `root` is the MISDP data tree (None = the legacy MISDP_ROOT)."""
    import json
    root = root or MISDP_ROOT
    if not os.path.isfile(os.path.join(root, "splits.json")):
        raise FileNotFoundError(f"MISDP data root {root!r} has no splits.json: a data tree needs splits.json (lists of stems, "
                                "instance records) and the CBF files its records name (<set>/<family>/<stem>.cbf, or the "
                                "legacy cbf/<family>/<stem>.cbf)")
    with open(os.path.join(root, "splits.json"), encoding="utf-8") as f:
        sp = json.load(f)
    out = []
    for stem in misdp_split_stems(sp, split):
        info = sp["instances"][stem]
        out.append((f"{info['family']}__{stem}", misdp_instance_file(root, stem, info)))
    return out


def misdp_records(root: str | None = None) -> dict:
    """The instance records of <root>/splits.json ({stem: record}); {} for a tree without splits.json.  `root` is the MISDP data
    tree (None = the legacy MISDP_ROOT).  A splits.json that exists but cannot be parsed raises."""
    import json
    path = os.path.join(root or MISDP_ROOT, "splits.json")
    if not os.path.isfile(path):
        return {}
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    if not isinstance(doc, dict):
        raise ValueError(f"{path!r} is not a JSON object")
    recs = doc.get("instances")
    return recs if isinstance(recs, dict) else {}
