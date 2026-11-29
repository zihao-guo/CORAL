"""MISDP (the CBF format): minimise c^T y + d over bounds, integrality, linear rows and PSD blocks.  The one module that knows CBF,
the PSD handler and the node-SDP worker.  Services: ``rt.psd`` (legality test, eigenvector cuts; any time) and ``rt.sdp`` (node SDP;
``solve`` answers ``unavailable`` outside the SOLVING stage)."""
from __future__ import annotations

import numpy as np

from s01_frontend.ingest.cbf import parse_cbf
from s02_solver.constraint import handler, psd
from s02_solver.instance import Attached
from s02_solver.instance.build import build_model, fingerprint_of_instance, fingerprint_of_model
from s02_solver.instance.data import Instance
from s02_solver.lb import cuts, node
from s02_solver.lb.dsdp import backend
from s02_solver.lb.worker import SdpWorker
from s02_solver.run.services import Frozen, require_solving

NAME = "misdp"
SETTINGS = {"presolving/donotmultaggr": True, "misc/scaleobj": False}   # no y is multi-aggregated; the node SDP's objective has offsets only
REFERENCES = ("res/baseline/misdp/scipsdp440_3600s/results.csv", "res/baseline/misdp/scipsdp440_600s/results.csv")

read = parse_cbf
fingerprint = fingerprint_of_instance


def build(model, data) -> Instance:
    return Instance(data, build_model(model, data))


def fingerprint_model(model, inst) -> str:
    return fingerprint_of_model(model, inst.y)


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
    return psd.check(data.blocks, y, tol).ok


def objective(data, y) -> float:
    return float(data.c @ np.asarray(y)) + data.d


class _Sdp(Frozen):
    def __init__(self, inst, worker):
        self._set(_inst=inst, _worker=worker)

    def solve(self, model, time_limit=None) -> node.NodeSdp:
        return node.solve(model, self._inst, self._worker, time_limit)

    def install(self, model, res, relax) -> dict:
        require_solving(model, "sdp.install")
        return node.install(model, res, relax)


class _Psd(Frozen):
    def __init__(self, inst, feastol):
        self._set(_inst=inst, _feastol=feastol)

    def check(self, y) -> psd.PsdCheck:
        return psd.check(self._inst.blocks, y, self._feastol)

    def eig_cuts(self, y, blocks=None, per_block: int = 1, tol: float = 0.0) -> list:
        return cuts.eig_cuts(self._inst, y, blocks, per_block, tol)

    def add_cuts(self, model, cut_list, owner=None, force: bool = False):
        require_solving(model, "psd.add_cuts")
        return cuts.add_cuts(model, self._inst, cut_list, owner, force)


def attach(model, inst, feastol: float, spawn, legality: bool = True) -> Attached:
    h = handler.include(model, inst, feastol) if legality else None
    worker = SdpWorker(backend.SOLVER_FILE)
    worker.allow_spawn = spawn
    return Attached((handler.NAME,) if h is not None else (), {"sdp": _Sdp(inst, worker), "psd": _Psd(inst, feastol)}, worker.close,
                    lambda: {"psd_handler": dict(h.counts) if h is not None else {}, "sdp_worker": dict(worker.stats)})
