"""Where the per-run opaque key lives, and what that protects.

The keyed opaque ids (``common.opaque``) hide the benchmark names from every LLM-visible text only while the LLM
cannot read the key.  Two layers keep the key away from it:

1. **Location.**  The key is NOT stored under the run directory (whose ``llm/work/<seq>`` directories are the working
   directories of the LLM subprocesses).  It lives in a separate keys directory, one sub-directory per run::

       $SEASCIP_KEYS_DIR/<run_id>/.opaque_key                    (the environment variable, when set)
       <out>/.keys/<run_id>/.opaque_key                          (default; ``<out>`` = the parent of the run directory)

   with ``run_id = <basename of <out>>__<basename of the run dir>``; the directories are 0700, the file 0600 and created
   exclusively (``O_EXCL``).  The path is recorded nowhere: not in the run configuration (it carries only
   ``runtime.opaque_key_sha``), not in any prompt or render.  A resume looks the file up at the same place.
2. **No tools.**  The LLM client of a run rejects every call in which the model issued a shell, file or other tool event
   (``CodexClient(reject_tools=True)``): the call fails, its output is never used, and it is never cached.

A keyed resume whose recorded ``opaque_key_sha`` matches a key found at the old location ``<run_dir>/.opaque_key`` moves it ONCE
into the keys directory (0600, ``O_EXCL``; the old file is removed) and appends the move to ``<run_dir>/KEY_MIGRATION.log`` (no
key material); a file that does not match the recorded hash is left alone and the resume fails closed.

The default location is outside ``<run_dir>`` but inside its parent output tree on the same filesystem: it is derivable
from a worker's working directory, so its secrecy is NOT isolation (``$SEASCIP_KEYS_DIR`` can point elsewhere).

Limits, stated plainly: for a local CLI agent (Codex) that runs as the SAME unix user as the orchestrator, filesystem
read isolation is impossible in-process.  Layer 2 detects (and discards) a call that read the key, but a model that read it
and said nothing about it in the emitted events would be undetected.  The structural fix is a provider that has no local
tools at all: the API-based LLM clients (OpenAI Responses, Claude Messages) never run a process on the host, so the key
cannot be read from the model's context.  Everything here is provider-agnostic: the key is a property of the run (``ensure_run_key``), not of
the LLM client.
"""
from __future__ import annotations

import contextlib
import fcntl
import logging
import os
import time

from common import opaque

ENV_KEYS_DIR = "SEASCIP_KEYS_DIR"
KEYS_SUBDIR = ".keys"


def run_id(run_dir: str) -> str:
    """``<basename of the output directory>__<basename of the run directory>``, e.g. ``20261031_120000__MISDP``."""
    rd = os.path.abspath(run_dir)
    return os.path.basename(os.path.dirname(rd)) + "__" + os.path.basename(rd)


def keys_root(run_dir: str) -> str:
    """The directory that holds the per-run key directories: ``$SEASCIP_KEYS_DIR`` if set, else ``<out>/.keys``."""
    env = os.environ.get(ENV_KEYS_DIR)
    if env:
        return os.path.abspath(env)
    return os.path.join(os.path.dirname(os.path.abspath(run_dir)), KEYS_SUBDIR)


def key_dir(run_dir: str) -> str:
    return os.path.join(keys_root(run_dir), run_id(run_dir))


def _private_dir(path: str) -> None:
    """Create ``path`` (and the missing parents) with mode 0700."""
    missing = []
    p = os.path.abspath(path)
    while p and not os.path.isdir(p):
        missing.append(p)
        p = os.path.dirname(p)
    for d in reversed(missing):
        try:
            os.mkdir(d, 0o700)
        except FileExistsError:
            pass
        os.chmod(d, 0o700)


LEGACY_LOG = "KEY_MIGRATION.log"


@contextlib.contextmanager
def _locked(run_dir: str):
    """Exclusive ``flock`` on ``<keys root>/<run_id>.lock`` (next to the key directory): every creation, migration and load of
    the key of a run is serialised, across threads and processes (the lock dies with its holder, so a crash cannot wedge it)."""
    root = keys_root(run_dir)
    _private_dir(root)
    fd = os.open(os.path.join(root, run_id(run_dir) + ".lock"), os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)                                                    # releases the lock


def _read_key(path: str):
    with open(path, encoding="ascii") as f:
        return bytes.fromhex(f.read().strip())


def _migrate_legacy(run_dir: str, kd: str, sha: str) -> bool:
    """Move a key stored at the OLD location ``<run_dir>/.opaque_key`` into the keys directory ``kd`` when it matches the
    recorded hash ``sha`` (the caller holds the run's lock).  The key is written to a temporary file (0600) and published by
    ``link`` -- never visible half-written, never overwriting a key; if the target appeared meanwhile its content is
    re-read and must match ``sha`` (else ``ValueError``).  Returns True when this call moved the key; False (nothing
    touched) when there is no legacy file or it does not match."""
    old = opaque.key_path(run_dir)
    if not os.path.isfile(old):
        return False
    try:
        key = _read_key(old)
        if opaque.key_sha(key) != sha:
            return False
    except (ValueError, OSError):
        return False
    _private_dir(kd)
    new = opaque.key_path(kd)
    tmp = os.path.join(kd, f".{opaque.KEY_FILE.lstrip('.')}.{os.getpid()}.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "w") as f:
            f.write(key.hex())
            f.flush()
            os.fsync(f.fileno())
        try:
            os.link(tmp, new)                                           # atomic, fails if the target exists
        except FileExistsError:                                         # published by someone else: verify, do not fail
            if opaque.key_sha(_read_key(new)) != sha:
                raise ValueError(f"{new} exists but does not match the run's opaque_key_sha {sha[:12]}")
            return False
        except OSError:                                                 # no hard links here: the lock makes rename safe
            os.replace(tmp, new)
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass
    try:
        os.remove(old)
    except OSError:
        os.remove(new)                                                  # keep exactly one copy: undo and fail closed
        raise
    line = f"{time.strftime('%Y-%m-%dT%H:%M:%S%z')} migrated the opaque key (sha {sha[:12]}) from {old} to {new}"
    with open(os.path.join(run_dir, LEGACY_LOG), "a", encoding="utf-8") as f:
        f.write(line + "\n")
    logging.getLogger("seascip").warning(line)
    return True


def ensure_run_key(run_dir: str, rt: dict, resume: bool):
    """``opaque.ensure_run_key`` with the key stored in the separate keys directory of the run (never under ``run_dir``).
    Same contract: a fresh start generates the key and records its hash in ``rt``; a keyed run needs the file and the
    matching hash; a resumed run recorded without a key stays unkeyed (and touches nothing).  Everything that creates,
    migrates or loads a key runs under the run's ``flock`` (concurrent resumes both succeed with the same key)."""
    kd = key_dir(run_dir)
    sha = rt.get("opaque_key_sha")
    if sha is None and resume:
        return opaque.ensure_run_key(kd, rt, resume)               # unkeyed: nothing to protect or create
    with _locked(run_dir):
        if sha is None:
            _private_dir(kd)                                       # a fresh start
        elif not os.path.isfile(opaque.key_path(kd)):
            _migrate_legacy(run_dir, kd, sha)                      # a pre-keystore keyed run: move its key once (hash-checked)
        return opaque.ensure_run_key(kd, rt, resume)
