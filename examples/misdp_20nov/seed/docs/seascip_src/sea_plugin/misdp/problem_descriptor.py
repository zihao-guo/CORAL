"""MISDP (the CBF format): minimise c^T y + d over bounds, integrality, linear rows and PSD blocks.  The descriptor of the type: it ties
CBF, the PSD handler and the node-SDP worker together.  Services: ``rt.psd`` (legality test, any time; ``add_cuts``, during the solve) and ``rt.sdp`` (node SDP;
``solve`` answers ``unavailable`` outside the SOLVING stage).

The SCIP reader of ``.cbf`` files is in this module too (``include_reader``, ``CbfReader``): ``model.readProblem("x.cbf")`` reads the instance, builds the
model (variables, objective, rows), attaches the PSD handler ``sea_psd`` and the services, and calls the program's ``register(model, inst, rt)``, all in
SCIP's stage PROBLEM (``Plugin.setup``).
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import warnings

import numpy as np
from pyscipopt import Reader, SCIP_RESULT

from sea_plugin import LEAN_EXPECT_ENV, LEAN_EXPECT_FIELDS, TOL
from sea_plugin.misdp import primal_certificate as exact, psd_handler, psd_checks
from sea_plugin.misdp.cbf import instance_name, parse_cbf, parse_cbf_bytes
from sea_plugin.misdp.lean_noop import Off
from sea_plugin.misdp.model import Instance, build_model, fingerprint_of_instance, fingerprint_of_model, psd_digest
from sea_plugin.misdp.sdp import relaxation_protocol, node_relaxation
from sea_plugin.misdp.sdp.worker import SdpWorker
from sea_plugin.problem_types import Attached
from sea_plugin.services import Frozen, require_solving

NAME = "misdp"
SETTINGS = {"presolving/donotmultaggr": True, "misc/scaleobj": False}   # no y is multi-aggregated; the node SDP's objective has offsets only

read = parse_cbf
fingerprint = fingerprint_of_instance


def parse_bytes(raw: bytes, path: str):
    """``read`` on bytes already read (``problem_types.load``): the instance is named after the file, as ``read`` names it."""
    return parse_cbf_bytes(raw, instance_name(path))


def build(model, data) -> Instance:
    return Instance(data, build_model(model, data))


def fingerprint_model(model, inst, att=None) -> str:
    """The original problem as SCIP holds it now, with the PSD constraints and (``att``) the digest of the block data the handler holds."""
    return fingerprint_of_model(model, inst.y, att.held() if att is not None else "")


def feasible(data, y, tol: float) -> bool:
    y = np.asarray(y, dtype=np.float64)
    if y.shape != (data.n,) or not np.all(np.isfinite(y)):
        return False
    if np.any(y < data.l - tol * np.maximum(1.0, np.abs(data.l))) or np.any(y > data.u + tol * np.maximum(1.0, np.abs(data.u))):
        return False
    yi = y[data.int_idx]
    if np.any(np.abs(yi - np.round(yi)) > tol):
        return False
    act = data.B @ y
    with np.errstate(invalid="ignore"):
        if np.any(act < data.b_lo - tol * np.maximum(1.0, np.abs(data.b_lo))) or \
                np.any(act > data.b_hi + tol * np.maximum(1.0, np.abs(data.b_hi))):
            return False
    return psd_checks.check(data.blocks, y, tol).ok


def certify(data, y, tol: float):
    """Whether a point the float test accepted lies in the kernel's feasible set, exactly (``misdp/primal_certificate.py``): a ``Verdict`` whose
    status is ``certified``, ``outside`` or ``unverified``."""
    return exact.certify(data, y, tol, psd_checks.EPSILON)


def objective(data, y) -> float:
    return float(data.c @ np.asarray(y)) + data.d


class _Sdp(Frozen):
    def __init__(self, inst, worker):
        self._set(_inst=inst, _worker=worker)

    def solve(self, model, time_limit=None) -> node_relaxation.NodeSdp:
        return node_relaxation.solve(model, self._inst, self._worker, time_limit)

    def install(self, model, res, relax) -> dict:
        require_solving(model, "sdp.install")
        return node_relaxation.install(model, res, relax)


class _Psd(Frozen):
    def __init__(self, inst):
        self._set(_inst=inst)

    def check(self, y) -> psd_checks.PsdCheck:
        return psd_checks.check(self._inst.blocks, y, TOL)

    def add_cuts(self, model, cut_list, owner=None, force: bool = False):
        require_solving(model, "psd.add_cuts")
        return psd_handler.add_cuts(model, self._inst, cut_list, owner, force)


def lean_service(inst, path, spawn, model):
    """``rt.lean``: the Lean bridge of the frozen individual in ``path`` for ``model`` (the one SCIP model the bridge belongs to), or, when there is none, ``Off``: the
    whole interface as no-ops, whose ``available()`` is false and says why.  The bridge module is imported here, not at import time: a solve without an individual
    loads no module of the Lean side."""
    if not path:
        return Off("no Lean individual configured")
    from sea_plugin.misdp import lean_bridge
    expect = expected_individual()
    if model is None:
        raise ValueError("a Lean bridge belongs to one SCIP model: model= is required")
    return lean_bridge.LeanBridge(inst, path, spawn, expect=expect, model=model)


def expected_individual():
    """``$SEA_LEAN_EXPECT``: a JSON object {manifest_sha, regen_sha, kernel_id} that the run recorded for its frozen individual (the engine passes it), or
    None.  The bridge compares the frozen directory with it before it starts Lean and reports a difference as ``lean.mismatch``; an object that does not name
    exactly these three fields is a mismatch too (the bridge decides: a record that checks fewer fields would accept more)."""
    text = os.environ.get(LEAN_EXPECT_ENV)
    if not text:
        return None
    try:
        doc = json.loads(text)
    except ValueError:
        doc = None
    if not isinstance(doc, dict) or not doc:
        raise ValueError(f"{LEAN_EXPECT_ENV} must be a JSON object with the recorded {', '.join(LEAN_EXPECT_FIELDS[:-1])} and {LEAN_EXPECT_FIELDS[-1]}")
    return doc


_LIBRARY: dict = {}


def library_problem(path: str = None) -> str:
    """"" if the node SDP library loads here, else one line saying why (which file, what the loader said).  Checked once per process, in a throwaway
    interpreter: the library needs ``libscip.so.10.1`` and ``libopenblas.so.0`` of THIS environment (its RUNPATH is the build machine's)."""
    path = path or relaxation_protocol.ws.LIB_PATH
    if path not in _LIBRARY:
        if not os.path.isfile(path):
            why = f"{path} is missing"
        else:
            try:
                r = subprocess.run([sys.executable, "-I", "-c", "import ctypes, sys; ctypes.CDLL(sys.argv[1])", path], capture_output=True, text=True, timeout=120)
                why = "" if r.returncode == 0 else f"{path} cannot be loaded: {(r.stderr.strip().splitlines() or ['no message'])[-1]}"
            except (OSError, subprocess.SubprocessError) as e:
                why = f"{path} could not be tested: {type(e).__name__}"
        _LIBRARY[path] = why
    return _LIBRARY[path]


def attach(model, inst, spawn, legality: bool = True) -> Attached:
    own = inst.private()                                             # the handler, rt.psd and rt.sdp work on this copy: nothing the program holds
    why = library_problem()
    if why:
        warnings.warn(f"sea_plugin: the node SDP is unavailable ({why}); rt.sdp.solve fails at every node and a program solves without it", RuntimeWarning,
                      stacklevel=2)
    h = psd_handler.include(model, own) if legality else None
    worker = SdpWorker(relaxation_protocol.SOLVER_FILE)
    worker.allow_spawn = spawn
    return Attached((psd_checks.HANDLER,) if h is not None else (), {"sdp": _Sdp(own, worker), "psd": _Psd(own)}, worker.close,
                    lambda: {"psd_handler": dict(h.counts) if h is not None else {}, "sdp_worker": dict(worker.stats)},
                    lambda: psd_digest(h.blocks) if h is not None else "")


READER_NAME = "sea_cbf"
EXTENSION = "cbf"


class CbfReader(Reader):
    def __init__(self, plugin):
        self.plugin = plugin

    def readerread(self, filename):
        self.plugin.setup(self.plugin.P.read(filename))
        return {"result": SCIP_RESULT.SUCCESS}


def include_reader(model, plugin) -> None:
    model.includeReader(CbfReader(plugin), READER_NAME, "CBF files with PSDCON (the MISDP problem type of sea_plugin)", EXTENSION)
