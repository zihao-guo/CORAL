"""The identity of the trusted Lean project (the kernel id) and its toolchain, and the two exceptions of the Lean side (``GateError``: the
individual may not be run; ``LeanError``: the Lean process failed).  Standard library only.

The kernel id is a hash of: the toolchain (release, ``lib/lean`` fingerprint, every package's build fingerprint), the sources of the project
(``lean-toolchain``, ``lakefile.toml``, ``lake-manifest.json``, ``GateMain.lean``, ``RunMain.lean``, ``SeaLb/*.lean``), the built artefacts that the
gate and the run processes load (the oleans of Core, Kernel, Driver, Gate and the native Core library), the Python files that run the trusted base
(``PY_FILES``: ``kernel_identity``, ``process``, ``frozen_individual`` and ``instance_text`` of this package, and ``misdp/primal_certificate.py``, whose exact conversion of numbers the writer
of the instance text uses) and the module of the gate stages (``gate_module``, label ``individual_gate.py``).  It is returned only if ``write_stamp``
(called by the explicit full build) stamped exactly this state; nothing is rebuilt implicitly.  ``kernel_id(project, None, tc)`` without ``gate_module`` (a run
of a frozen individual: the gate stages do not run) takes the digest of the gate module from the stamp and recomputes everything else.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from typing import Dict, List, Optional, Sequence, Tuple


class GateError(RuntimeError):
    """The individual may not be run: it was not accepted by the gate, or the files / the trusted kernel changed since."""


class LeanError(RuntimeError):
    """The Lean process died, timed out, or answered with an error."""


PLUGIN_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))     # ``sea_plugin``
PY_FILES = ("lean/kernel_identity.py", "lean/process.py", "lean/frozen_individual.py", "lean/instance_text.py", "misdp/primal_certificate.py")     # the Python (below ``sea_plugin``) that runs the trusted base
GATE_LABEL = "individual_gate.py"                                                         # the label of the gate-stage module among the parts
LOADED_MODULES = ("Core", "Kernel", "Driver", "Gate")                          # the modules the gate and run processes load (the rest is built but not loaded)


def clean_env() -> Dict[str, str]:
    """The environment of the processes that ask ``lake`` / ``lean`` or build the project: a fixed ``PATH`` and the caller's ``HOME`` (``/`` without one)."""
    return {"PATH": "/usr/bin:/bin", "HOME": os.environ.get("HOME", "/")}


def lake_bin() -> str:
    p = os.path.join(sys.prefix, "bin", "lake")
    return p if os.path.exists(p) else (shutil.which("lake") or p)


def core_so(project: str) -> str:
    return os.path.join(project, ".lake", "build", "lib", "libsealb_SeaLbCore.so")


def stamp_path(project: str) -> str:
    return os.path.join(project, ".lake", "build", "kernel.stamp")


_TC: Dict[str, Dict[str, object]] = {}
_HASHES: Dict[str, Tuple[int, int, str]] = {}


def toolchain(project: str, lake: Optional[str]) -> Dict[str, object]:
    """The toolchain and the trusted library path of the project, from ``lake env`` (once per project and Python process):
    ``{"sysroot", "lean", "elan", "lean_path": [..], "version"}``."""
    if project not in _TC:
        lake = lake or lake_bin()

        def get(var: str) -> str:
            r = subprocess.run([lake, "env", "printenv", var], cwd=project, capture_output=True, text=True, timeout=120, env=clean_env())
            if r.returncode != 0 or not r.stdout.strip():
                raise GateError(f"lake env printenv {var} failed: {r.stderr.strip()[:500]}")
            return r.stdout.strip()
        sysroot = get("LEAN_SYSROOT")
        lean = os.path.join(sysroot, "bin", "lean")
        v = subprocess.run([lean, "--version"], capture_output=True, text=True, timeout=120, env=clean_env())
        _TC[project] = {"sysroot": sysroot, "lean": lean, "elan": os.path.dirname(os.path.dirname(sysroot)),
                        "lean_path": get("LEAN_PATH").split(os.pathsep), "version": v.stdout.strip()}
    return _TC[project]


_LEAN_VERSION = re.compile(r"Lean \(version (\d+\.\d+\.\d+), [^,()]+, commit [0-9a-f]{40}, Release\)")


def release_issues(toolchain: str, lakefile: str, lean_version: Optional[str] = None) -> List[str]:
    """Why the Lean toolchain or Mathlib that these texts name is not a stable release; the empty list: both are.  ``toolchain`` is the content of
    ``lean-toolchain`` (it must be ``leanprover/lean4:vX.Y.Z``: a name with ``-rc``, ``nightly`` or ``pr-release`` in it is a development version),
    ``lakefile`` the content of ``lakefile.toml`` (the ``rev`` of the ``mathlib`` requirement must be a version tag ``vX.Y.Z``, not a branch or a commit,
    and the same version as the toolchain, which is what Mathlib's tag for a stable toolchain is), ``lean_version`` the output of ``lean --version``
    when given (``Lean (version X.Y.Z, <platform>, commit <40 hex>, Release)`` with the version of the toolchain file)."""
    import tomllib
    issues: List[str] = []
    tc = toolchain.strip()
    for bad in ("-rc", "nightly", "pr-release"):
        if bad in tc:
            issues.append(f"lean-toolchain {tc!r} names a development version ('{bad}')")
    m = re.fullmatch(r"leanprover/lean4:(v\d+\.\d+\.\d+)", tc)
    if m is None and not issues:
        issues.append(f"lean-toolchain {tc!r} is not of the form 'leanprover/lean4:vX.Y.Z'")
    try:
        reqs = tomllib.loads(lakefile).get("require", [])
    except tomllib.TOMLDecodeError as e:
        reqs = []
        issues.append(f"lakefile.toml cannot be read: {e}")
    revs = [r.get("rev") for r in reqs if isinstance(r, dict) and r.get("name") == "mathlib"]
    if len(revs) != 1:
        issues.append(f"lakefile.toml has {len(revs)} requirement(s) of mathlib (one expected)")
    else:
        rev = revs[0]
        if not isinstance(rev, str) or not re.fullmatch(r"v\d+\.\d+\.\d+", rev):
            issues.append(f"the Mathlib rev {rev!r} is not a version tag vX.Y.Z (a branch, a commit or a pre-release tag is not a release)")
        elif m is not None and rev != m.group(1):
            issues.append(f"the Mathlib rev {rev!r} is not the tag of the toolchain {m.group(1)!r}")
    if lean_version is not None:
        v = _LEAN_VERSION.fullmatch(lean_version.strip())
        if v is None:
            issues.append(f"`lean --version` says {lean_version.strip()!r}: not 'Lean (version X.Y.Z, <platform>, commit <hash>, Release)'")
        elif m is not None and "v" + v.group(1) != m.group(1):
            issues.append(f"`lean --version` reports version {v.group(1)}, the toolchain file names {m.group(1)}")
    return issues


TOOLCHAIN_KEYS = ("sysroot", "lean", "elan", "lean_path", "version")


def toolchain_issues(tc) -> List[str]:
    """What is missing or malformed in a toolchain record (``toolchain`` returns a complete one; the manifest of a frozen individual carries one);
    the empty list: it is complete.  A record is never completed by running ``lake`` or ``lean``: that is what a caller of ``toolchain`` chooses."""
    if not isinstance(tc, dict):
        return ["no toolchain record"]
    bad = [k for k in TOOLCHAIN_KEYS if k != "lean_path" and not (isinstance(tc.get(k), str) and tc[k])]
    lp = tc.get("lean_path")
    if not (isinstance(lp, list) and lp and all(isinstance(x, str) and x for x in lp)):
        bad.append("lean_path")
    return [f"the toolchain record lacks {', '.join(sorted(bad))}"] if bad else []


def sha_uncached(path: str) -> str:
    """sha256 of a file, read now: no ``stat``, no cache."""
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def sha_file(path: str, fresh: bool = False) -> str:
    """sha256 of a file; a hash seen already for the same (mtime, size) is reused unless ``fresh``."""
    st = os.stat(path)
    hit = _HASHES.get(path)
    if not fresh and hit is not None and hit[0] == st.st_mtime_ns and hit[1] == st.st_size:
        return hit[2]
    digest = sha_uncached(path)
    _HASHES[path] = (st.st_mtime_ns, st.st_size, digest)
    return digest


_FP_CACHE: Dict[str, Tuple[float, str]] = {}
_FP_TTL = 60.0          # seconds a tree fingerprint is reused inside one Python process (the toolchain and packages do not change while we run)


def fingerprint(root: str) -> str:
    """Cheap identity of a tree we use but do not build: number of files, total bytes, newest modification time (no content hashing); reused for
    ``_FP_TTL`` seconds."""
    hit = _FP_CACHE.get(root)
    if hit is not None and time.time() - hit[0] < _FP_TTL:
        return hit[1]
    fp = fingerprint_walk(root)
    _FP_CACHE[root] = (time.time(), fp)
    return fp


def fingerprint_walk(root: str) -> str:
    n, total, newest = 0, 0, 0
    stack = [root]
    while stack:
        d = stack.pop()
        try:
            with os.scandir(d) as it:
                for e in it:
                    if e.is_dir(follow_symlinks=False):
                        stack.append(e.path)
                    else:
                        st = e.stat(follow_symlinks=False)
                        n += 1
                        total += st.st_size
                        if st.st_mtime_ns > newest:
                            newest = st.st_mtime_ns
        except OSError:
            continue
    return f"{n}:{total}:{newest}"


def modules(project: str) -> List[Tuple[str, str, List[str]]]:
    """``(name, source, built)`` of every ``SeaLb/*.lean`` module of the project, in name order: ``built`` is the olean made from the source, and for ``Core`` the native library too."""
    sources, oleans = os.path.join(project, "SeaLb"), os.path.join(project, ".lake", "build", "lib", "lean", "SeaLb")
    names = sorted(os.path.splitext(f)[0] for f in os.listdir(sources) if f.endswith(".lean"))
    return [(m, os.path.join(sources, m + ".lean"), [os.path.join(oleans, m + ".olean")] + ([core_so(project)] if m == "Core" else [])) for m in names]


def trusted_parts(project: str, gate_module: Optional[str], tc: Dict[str, object], fresh: bool = False) -> List[Tuple[str, str]]:
    """The identity of the trusted base that is built or used here, as (label, digest) pairs (see the module docstring).  ``gate_module``: the file
    of the gate stages (hashed, label ``GATE_LABEL``); None: no gate part (``kernel_id`` takes its digest from the stamp).  ``tc``: the toolchain record (``toolchain`` asks ``lake`` and
    ``lean`` for it: the build and the gate do that; the manifest of a frozen individual carries one); it must be complete and nothing is run for it (``GateError``
    otherwise).  ``fresh``: no cached hash or fingerprint is used.  Raises ``GateError`` if a source is newer than its artefact or an artefact is
    missing, or the toolchain / Mathlib is not a stable release."""
    bad_tc = toolchain_issues(tc)
    if bad_tc:
        raise GateError(bad_tc[0] + ": the individual has to be frozen again")
    srcs = [os.path.join(project, f) for f in ("lean-toolchain", "lakefile.toml", "lake-manifest.json", "GateMain.lean", "RunMain.lean")]
    arts: List[str] = []
    stale: List[str] = []
    for m, src, built in modules(project):
        srcs.append(src)
        for art in built:
            if not os.path.isfile(art):
                stale.append(f"{os.path.relpath(art, project)} is missing")
            elif os.path.getmtime(art) < os.path.getmtime(src):
                stale.append(f"{os.path.relpath(src, project)} is newer than {os.path.relpath(art, project)}")
            elif m in LOADED_MODULES:
                arts.append(art)
    if stale:
        raise GateError("the trusted Lean project is not built: " + "; ".join(stale) + " (run s03_evolve.lb.individual_gate.build())")
    with open(srcs[0], encoding="utf-8") as f1, open(srcs[1], encoding="utf-8") as f2:
        bad = release_issues(f1.read(), f2.read(), tc["version"])
    if bad:                                                                    # a development version of Lean or Mathlib is never trusted
        raise GateError("the Lean toolchain or Mathlib is not a stable release: " + "; ".join(bad))
    sysroot = tc["sysroot"]
    parts: List[Tuple[str, str]] = [("toolchain", os.path.basename(sysroot)), ("toolchain lib/lean", fingerprint(os.path.join(sysroot, "lib", "lean")))]
    pk = os.path.join(project, ".lake", "packages")
    for name in sorted(os.listdir(pk)) if os.path.isdir(pk) else []:
        parts.append((f"package {name}", fingerprint(os.path.join(pk, name, ".lake", "build"))))
    for p in srcs + arts:
        if not os.path.isfile(p):
            raise GateError(f"trusted file {p} is missing")
        parts.append((os.path.relpath(p, project), sha_file(p, fresh)))
    for f in PY_FILES:
        parts.append(("sea_plugin/" + f, sha_file(os.path.join(PLUGIN_DIR, f), fresh)))      # the label does not depend on where the package lives
    if gate_module is not None:
        parts.append((GATE_LABEL, sha_file(gate_module, fresh)))
    return parts


def _read_stamp(project: str) -> Tuple[str, Dict[str, str]]:
    """``(hash, {label: digest})`` of the stamp file; ``("", {})`` if there is none or it is malformed."""
    try:
        with open(stamp_path(project), encoding="utf-8") as f:
            st = json.load(f)
        return st["hash"], dict(iter(st["parts"]))
    except (OSError, ValueError, KeyError, TypeError):
        return "", {}


def digest(parts: Sequence[Tuple[str, str]]) -> str:
    h = hashlib.sha256()
    for label, d in parts:
        h.update(label.encode() + b"\0" + d.encode() + b"\n")
    return h.hexdigest()


def kernel_id(project: str, gate_module: Optional[str], tc: Dict[str, object], fresh: bool = False) -> str:
    """The identity of the trusted base (see ``trusted_parts``), returned only if ``write_stamp`` stamped exactly this state; otherwise
    ``GateError`` naming what differs (a partial rebuild by hand, an edit, a changed toolchain or package all invalidate it)."""
    parts = trusted_parts(project, gate_module, tc, fresh)
    stamp, old = _read_stamp(project)
    if gate_module is None:                                                    # a run of a frozen individual: the gate stages do not run, their digest is the stamp's
        parts.append((GATE_LABEL, old.get(GATE_LABEL, "")))
    h = digest(parts)
    if stamp != h:
        now = dict(parts)
        diff = [lab for lab, d in parts if old.get(lab) != d] + [lab for lab in old if lab not in now]
        raise GateError("the trusted Lean project is not in the state stamped by the last full build (no stamp, a partial rebuild, an edit or a "
                        "changed toolchain / package): run s03_evolve.lb.individual_gate.build().  Differs: " + (", ".join(diff[:8]) or "no stamp"))
    return h


def write_stamp(project: str, gate_module: str, tc: Dict[str, object]) -> str:
    """Stamp the state after a successful full build (the caller ran ``lake build``); returns the kernel id."""
    parts = trusted_parts(project, gate_module, tc)
    h = digest(parts)
    with open(stamp_path(project), "w", encoding="utf-8") as f:
        json.dump({"hash": h, "parts": parts}, f)
    return h
