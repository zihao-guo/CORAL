"""The checks of a frozen individual that need no gate stage: ``verify_gate`` (the verdict of the gate, the files, the kernel id) and ``frozen_ok``
(the manifest ``individual.json`` on top of it).  Standard library only.

A frozen directory holds ``Ind.lean``, ``build/{Ind.olean, Ind.ilean, check.json}``, ``gate/{regen/Ind.olean, structure.json, syntax.json}`` and
``individual.json``, every file and every directory read-only (``remove_tree`` deletes one); ``lean.stderr``, the log of a Lean process, is not part of it (``RUNTIME``).  ``individual.json`` has the shas that the gate
established, ``files`` (the sha256 of every file by sorted relative path), ``manifest_sha`` (of its own content without that field), ``tol`` / ``zero``
and ``lean`` = ``{"project", "toolchain"}``, where the Lean project and its toolchain are (the manifest is where a run of the individual finds them).
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
from typing import Callable, Optional

from sea_plugin.lean import kernel_identity
from sea_plugin.lean.kernel_identity import GateError

MANIFEST = "individual.json"
SHAS = ("ind_sha", "olean_sha", "regen_sha", "kernel_id")
STDERR_LOG = "lean.stderr"                 # the log of a Lean process (``process.LeanProc`` writes it into the caller's work directory)
MODULE = "Ind.olean"                 # the individual's module: the one file of the module directory
RUNTIME = (STDERR_LOG,)                    # written by every Lean process that runs the individual: not part of the individual
STAGES_RUN = ["size", "syntax", "compile", "structure"]   # the stages a complete check runs, in order: what ``verify_gate`` requires in ``check.json``


def files_sha(d: str) -> dict:
    """{sorted relative path: sha256, read now} of every file of ``d`` except the manifest and the run-time log."""
    out = {}
    for dirpath, dirs, names in os.walk(d):
        dirs.sort()
        for name in names:
            path = os.path.join(dirpath, name)
            rel = os.path.relpath(path, d)
            if rel != MANIFEST and rel not in RUNTIME:
                out[rel] = kernel_identity.sha_uncached(path)
    return dict(sorted(out.items()))


def self_sha(m: dict) -> str:
    """The sha256 of the manifest without its own ``manifest_sha`` (canonical JSON)."""
    body = {k: v for k, v in m.items() if k != "manifest_sha"}
    return hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def read_verdict(path: str) -> Optional[dict]:
    try:
        with open(path, encoding="utf-8") as f:
            v = json.load(f)
        return v if isinstance(v, dict) else None
    except (OSError, ValueError):
        return None


def verify_gate(ind_dir, *, project: str, gate_module: Optional[str] = None, tc: dict, partial: bool = False) -> dict:
    """The conditions under which an individual may be run: ``build/check.json`` says ok, lists the complete set of stages (``STAGES_RUN``) as run and
    no structure-stage switch, and the sha256 of ``Ind.lean``, of ``Ind.olean``, of the regenerated module ``gate/regen/Ind.olean`` (the one that is
    run) and the kernel id match the files; ``build/`` and ``gate/regen/`` hold nothing else.  Raises ``GateError`` otherwise; returns the verdict.
    ``partial`` is for the gate's own controls only (a verdict of a check that started at a later stage or ran with test switches)."""
    ind_dir = os.path.abspath(str(ind_dir))
    build = os.path.join(ind_dir, "build")
    v = read_verdict(os.path.join(build, "check.json"))
    if v is None:
        raise GateError(f"{build}/check.json is missing or unreadable: run check_individual first")
    if v.get("ok") is not True or v.get("stage") != "ok":
        raise GateError(f"the individual was not accepted by the gate (stage {v.get('stage')!r})")
    if not partial:
        if v.get("stages") != STAGES_RUN:
            raise GateError(f"the verdict does not come from the complete gate (stages that ran: {v.get('stages')!r}, required: {STAGES_RUN}): "
                            "run check_individual")
        if v.get("flags") != []:
            raise GateError(f"the verdict was produced with test switches of the gate ({v.get('flags')!r}): run check_individual")
    src, olean = os.path.join(ind_dir, "Ind.lean"), os.path.join(build, MODULE)
    for p in (src, olean):
        if os.path.islink(p) or not os.path.isfile(p):
            raise GateError(f"{p} is not a regular file")
    if kernel_identity.sha_file(src) != v.get("ind_sha"):
        raise GateError("Ind.lean changed after the check")
    if kernel_identity.sha_file(olean) != v.get("olean_sha"):
        raise GateError("Ind.olean changed after the check")
    regen = os.path.join(ind_dir, "gate", "regen", MODULE)
    if os.path.islink(regen) or not os.path.isfile(regen):
        raise GateError(f"{regen} is missing: check the individual again")
    if kernel_identity.sha_file(regen) != v.get("regen_sha"):
        raise GateError("the regenerated module changed after the check")
    if os.listdir(os.path.dirname(regen)) != [MODULE]:
        raise GateError("gate/regen/ holds unexpected files")
    extra = sorted(set(os.listdir(build)) - {MODULE, "Ind.ilean", "check.json"})
    if extra:
        raise GateError("build/ holds unexpected files: " + ", ".join(extra))
    if kernel_identity.kernel_id(project, gate_module, tc) != v.get("kernel_id"):
        raise GateError("the trusted Lean kernel was rebuilt after the check: check the individual again")
    return v


def load_manifest(d: str) -> dict:
    """The manifest of the frozen directory ``d`` (``GateError`` if it is missing, unreadable or incomplete)."""
    path = os.path.join(d, MANIFEST)
    if os.path.islink(path) or not os.path.isfile(path):
        raise GateError(f"{path} is missing: not a frozen individual")
    try:
        with open(path, encoding="utf-8") as f:
            m = json.load(f)
        if not (isinstance(m, dict) and all(isinstance(m.get(k), str) and m[k] for k in SHAS) and "tol" in m and "zero" in m):
            raise ValueError("the manifest lacks a required field")
    except (OSError, ValueError) as e:
        raise GateError(f"{path} is unreadable or incomplete: {type(e).__name__}") from e
    return m


def remove_tree(root: str) -> None:
    """Delete a directory tree whose directories and files may be read-only (a frozen individual is): the permissions are restored first.  Errors are ignored."""
    for dirpath, _dirs, files in os.walk(root):
        try:
            os.chmod(dirpath, 0o755)
        except OSError:
            pass
        for name in files:
            p = os.path.join(dirpath, name)
            if not os.path.islink(p):
                try:
                    os.chmod(p, 0o644)
                except OSError:
                    pass
    shutil.rmtree(root, ignore_errors=True)


def regen_bytes(d: str, m: dict) -> bytes:
    """The regenerated module of the frozen directory ``d`` (``gate/regen/Ind.olean``) read ONCE and hashed against the manifest's ``regen_sha``: the
    caller hands exactly these bytes to Lean (never the path), so what ran is what was checked.  ``GateError`` if it is not a regular file or its
    bytes are not the ones the manifest names."""
    path = os.path.join(os.path.abspath(d), "gate", "regen", MODULE)
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
        with os.fdopen(fd, "rb") as f:
            raw = f.read()
    except OSError as e:
        raise GateError(f"{path} cannot be read ({type(e).__name__}): not a regular file") from e
    if hashlib.sha256(raw).hexdigest() != m["regen_sha"]:
        raise GateError("the regenerated module changed after the frozen directory was checked (its bytes are not those of the manifest's regen_sha)")
    return raw


def frozen_ok(d: str, *, tol=None, zero=None, verify: Optional[Callable[[str], dict]] = None, kernel_now: Optional[Callable[[], str]] = None,
              manifest: Optional[dict] = None) -> dict:
    """The check a run calls before it starts a frozen individual in ``d``: -> the manifest, or ``GateError`` (a changed byte of any file, an added
    or removed file, a manifest that differs from its own hash, from the gate's verdict or from the files, another kernel than the current one,
    other solver tolerances).  All shas are recomputed now from fresh reads.  ``tol`` / ``zero``: the solver's numbers (None: not compared);
    ``verify`` / ``kernel_now``: the gate check and the current kernel id (default: ``verify_gate`` and ``kernel_identity.kernel_id`` of the project in the
    manifest; the gate-side module passes its own, a check passes stubs).  ``manifest``: the manifest of ``d`` that the caller has read already (``load_manifest``) and
    compared with a record: everything here is checked against THAT one, the file is not read again."""
    d = os.path.abspath(d)
    m = load_manifest(d) if manifest is None else manifest
    if m.get("manifest_sha") != self_sha(m):
        raise GateError(f"{MANIFEST} does not match its own manifest_sha: it was changed")
    lean = m.get("lean") or {}
    project, tc = lean.get("project"), lean.get("toolchain")
    if verify is None or kernel_now is None:
        if not project:
            raise GateError(f"{MANIFEST} names no Lean project")
        issues = kernel_identity.toolchain_issues(tc)               # the record of the manifest is used as it is: no `lake`, no `lean --version` is run for it
        if issues:
            raise GateError(f"{MANIFEST}: {issues[0]}: freeze the individual again")
    if verify is None:
        verify = lambda dd: verify_gate(dd, project=project, tc=tc)           # noqa: E731
    if kernel_now is None:
        kernel_now = lambda: kernel_identity.kernel_id(project, None, tc)              # noqa: E731
    v = verify(d)                                                              # the verdict, the files, the extras, the kernel id of the verdict
    for k in SHAS:
        if m[k] != v.get(k):
            raise GateError(f"{MANIFEST}: {k} differs from the gate's verdict")
    now, was = files_sha(d), m.get("files")                                    # every file, read now
    if not isinstance(was, dict) or now != was:
        diff = sorted(set(now) ^ set(was or {}) | {k for k in now if k in (was or {}) and now[k] != was[k]})
        raise GateError(f"the frozen directory differs from {MANIFEST}: {', '.join(diff[:6]) or 'files'}")
    for k, rel in (("ind_sha", "Ind.lean"), ("olean_sha", os.path.join("build", MODULE)), ("regen_sha", os.path.join("gate", "regen", MODULE))):
        if now.get(rel) != m[k]:
            raise GateError(f"{rel} differs from {MANIFEST} ({k})")
    if m["kernel_id"] != kernel_now():
        raise GateError(f"{MANIFEST}: the kernel id is not the current kernel's")
    if tol is not None and (m["tol"], m["zero"]) != (tol, zero):
        raise GateError(f"{MANIFEST}: tol / zero ({m['tol']!r}, {m['zero']!r}) are not the solver's current ({tol!r}, {zero!r})")
    return m
