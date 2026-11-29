"""Opaque identifiers for instances and instance groups in everything an LLM sees.

The candidate view and the research digests never print a benchmark instance name or a family name.  An instance is shown
as ``i`` + 8 hex digits, a group of instances as ``g`` + 4 hex digits.

Keyed scheme: the id is an HMAC-SHA256 of the bare stem under a per-run random 32-byte key, so the public
benchmark names cannot be hashed offline to recover it.  The orchestrator generates the key at run start
(``ensure_run_key``), stores it outside every work directory (``keystore``, mode 0600), records only its hash
(``runtime.opaque_key_sha``) in the run config; it is not passed to the evaluation subprocesses.  In-process call sites pass
``run_key()``.  ``key=None`` is the old unkeyed scheme (dictionary-recoverable; renderings then say ``opaque_keyed: false``).
"""
from __future__ import annotations

import hashlib
import hmac
import os
import secrets

_SALT = "seascip-opaque-v1:"
KEY_FILE = ".opaque_key"
KEY_BYTES = 32
_RUN_KEY: bytes | None = None


def _key(key) -> bytes | None:
    if key is None:
        return None
    if isinstance(key, str):
        key = bytes.fromhex(key)
    if not isinstance(key, (bytes, bytearray)) or len(key) < 16:
        raise ValueError("opaque key must be at least 16 bytes (a run key has 32)")
    return bytes(key)


def _digest(kind: str, text: str, n: int, key=None) -> str:
    k = _key(key)
    if k is None:
        return hashlib.sha256((_SALT + kind + ":" + text).encode("utf-8")).hexdigest()[:n]
    return hmac.new(k, (kind + ":" + text).encode("utf-8"), hashlib.sha256).hexdigest()[:n]


def stem_of(name) -> str:
    """Bare instance stem of ``Family__stem`` / ``stem`` / ``Family/stem``."""
    s = str(name)
    if "__" in s:
        s = s.split("__", 1)[1]
    return s.rsplit("/", 1)[-1]


def opaque_id(name, key=None) -> str:
    """Opaque instance id, e.g. ``i3fa09c1e`` (the same for ``Family__stem`` and ``stem``); HMAC-SHA256 under ``key`` when
    given, the old unkeyed scheme when ``key`` is None."""
    return "i" + _digest("inst", stem_of(name), 8, key)


def group_id(label, key=None) -> str:
    """Opaque id of an instance group (a family label), e.g. ``g5b2e``; ``?`` stays ``?``."""
    s = str(label)
    return s if s in ("", "?") else "g" + _digest("group", s, 4, key)


# ------------------------------------------------------------------------------------------------ run key management
def key_sha(key) -> str:
    return hashlib.sha256(_key(key)).hexdigest()


def set_run_key(key) -> None:
    global _RUN_KEY
    _RUN_KEY = _key(key)


def run_key() -> bytes | None:
    """The in-process key of the current run (None: unkeyed)."""
    return _RUN_KEY


def keyed_flag() -> bool:
    return _RUN_KEY is not None


def key_path(run_dir: str) -> str:
    return os.path.join(run_dir, KEY_FILE)


def ensure_run_key(run_dir: str, rt: dict, resume: bool) -> bytes | None:
    """Make the run's key available in-process and record its hash in the runtime config dict ``rt`` (the caller persists it).

    * fresh start (no ``opaque_key_sha`` in ``rt``, not a resume): generate 32 random bytes, write ``<run_dir>/.opaque_key``
      exclusively with mode 0600, set ``rt["opaque_key_sha"]``;
    * keyed run (``opaque_key_sha`` present): the file must exist and match the hash, else ``ValueError`` (a keyed run is
      never silently continued unkeyed or with a new key);
    * a resumed run recorded without a key stays unkeyed (returns None).
    The key is installed with ``set_run_key``."""
    sha = rt.get("opaque_key_sha")
    path = key_path(run_dir)
    if sha is None:
        if resume:
            set_run_key(None)
            return None
        os.makedirs(run_dir, exist_ok=True)
        key = secrets.token_bytes(KEY_BYTES)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(key.hex())
        rt["opaque_key_sha"] = key_sha(key)
        set_run_key(key)
        return key
    if not os.path.isfile(path):
        raise ValueError(f"keyed run (opaque_key_sha {sha[:12]}) but {path} is missing: refusing to continue")
    with open(path, encoding="ascii") as f:
        key = bytes.fromhex(f.read().strip())
    if key_sha(key) != sha:
        raise ValueError(f"{path} does not match the run's opaque_key_sha {sha[:12]}")
    set_run_key(key)
    return key
