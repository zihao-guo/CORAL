"""What ``rt.lean`` is: the cuts of a FROZEN Lean individual, brought into a SCIP model of an MISDP.  Nothing happens unless a program calls it.

    b = lean_bridge.LeanBridge(inst, frozen_dir, spawn=None, model=model)     # ``inst``: the read-only Instance of the run; ``frozen_dir``: ``lb freeze`` wrote it
    b.available()                                       # (True, "") or (False, why): the frozen directory is verified, no process is started
    model.includeSepa(b.sepa(maxdepth=0, max_cuts=50), "my_lean", "Lean cuts", priority=-1000, freq=1)     # the fixed separator; the program includes it
    b.cuts(model, y=None, per_block=8, time_limit=None) # exact proved cuts at a point (the LP point of the model when ``y`` is None)
    b.add(model, cuts, owner=None)                      # -> (rows submitted, node empty): global removable rows
    b.stats                                             # {calls, cuts, rows, dropped: {reason: n}, failures, seconds}; b.submitted: the float rows submitted

``stats["rows"]`` and ``b.submitted`` (also ``b.added``) count the rows handed to SCIP's separation storage (``addCut``): SCIP may still drop one as
redundant, turn a one-term row into a bound change, or remove it later (a removable row ages out; a restart clears them), and the bridge does not
see that.  ``stats["dropped"]`` has the reasons ``DROPPED`` for a cut that became no row: ``trivial`` (it holds anyway), ``free_variable`` (it needs a
bound that does not exist), ``nonfinite`` (a number beyond the float range), ``duplicate`` (the same row was submitted before), ``changed_by_scip`` (the
row as SCIP stored it differs from the one that was planned: a coefficient SCIP drops, a variable it substitutes, a constant it moves: the row is
not submitted), ``ill_conditioned`` (the row cannot be evaluated in binary64 well enough: see ``float_cut_row.py``) and ``foreign`` (a cut this bridge did not prove in its
current Lean process, or any call with a model other than the one the bridge belongs to: ``ExactCut`` is immutable and carries its issuer).  The bridge belongs
to ONE model: the one ``model=`` names (the plugin names the model it was made for and requires it).  ``cuts``, ``add`` and the separator refuse every
other model object, and a bridge made without a model refuses all (counted ``foreign``, nothing issued, no row, never "infeasible"); a bridge never adopts a model it is shown.
A bridge that has switched itself off answers like ``lean_noop.Off``, the ``rt.lean`` of a run without a source: ``cuts`` gives ``[]``, ``add`` gives ``(0, False)``, its separator
never runs, and ``available()`` is false (``lean_noop.Available``: falsy exactly when the source is unavailable, a pair otherwise).

What the bridge touches at run time (nothing else): READS, by Python, of the frozen directory (every file: the checks hash them), of the Lean project
directory of the manifest (``lean.project``: the sources, ``.lake/build`` and the packages' ``.lake/build``, for the kernel id) and of the toolchain
(``lean.toolchain.sysroot/lib/lean``: sizes and times only); by the Lean process in its sandbox, bound read-only: the toolchain directory
(``lean.toolchain_dir``), the project, the system libraries, the instance text and the regenerated module, both as files of the work directory.
WRITES: one directory made by ``tempfile.mkdtemp`` (``sea_lean_*``: the instance text, a private copy of the regenerated module and ``lean.stderr``),
refused when it would lie inside a directory that the sandbox binds read-only or that holds the individual, removed at close.  No process is
started by any check of the frozen directory: the manifest carries the toolchain, and a manifest whose record is incomplete is refused.

The Lean process is started LAZILY at the first ``cuts`` call, in this order: the frozen directory is verified (``frozen_ok``: every file, the
manifest, the kernel, the solver's tolerances); the regenerated module is read ONCE and its bytes are hashed against the manifest; the work directory
is made (and its removal registered) and receives that module and the instance text, which is written from the bridge's OWN copy of the instance
(``inst.private()``, taken when the bridge is made: the program can change what it holds, not this); the
process starts on those two files under ``spawn`` when given (a zero-argument context manager factory: the solver stage's permission to start a process,
``runtime_spawn``, which ``Plugin`` always passes; standalone it may be absent); once it reports ready, what it loaded is
compared with what was written (the numbers in the ready line, and its ``dump`` of the instance: the same sha256) and the kernel id is computed
again, every file of the trusted project hashed from its bytes.  What stays open: a file of the trusted project replaced IN PLACE after that last check;
a change of the toolchain or of a package tree during the start (their part of the kernel id is a fingerprint of sizes and times that is walked once per 60 s,
0.5 s of work, not twice) and any toolchain binary, which is never content-hashed.  The process dies with the parent (the sandbox's
``--die-with-parent``) and when the bridge is closed or collected.  A Lean failure, a reply that is not exactly what the protocol defines, or a
timeout switches the bridge off for the rest of the run (``cuts`` returns nothing) and is counted.

The cuts are PROVED valid for ``Feas`` of the instance text (the kernel's feasible set: the points the solver side accepts).  A cut becomes a float
row by ``float_cut_row.float_row`` over the box of the GLOBAL bounds of the transformed variables, widened by the kernel's ``beta`` and rounded outward, so
that the row is implied by the proved cut at every point of the box; what cannot be done without an assumption is refused and counted by reason.  The
evaluation guard of ``float_row`` (``cond`` = a sixteenth of SCIP's feasibility tolerance) refuses a row whose activity cannot be evaluated in binary64 to that
accuracy on the box (huge terms that cancel) and lowers the side of the others by the evaluation error bound.
SCIP's own handling of the row is observed, not assumed (``add``): its zero test drops a coefficient with ``|a| <= epsilon`` and the row would be
stronger than the cut, so such a coefficient is dropped (and paid for) by ``float_row`` first; so is the term of a variable of status FIXED (SCIP moves it
into the row constant: the term is replaced by the worst case over the variable's box); and the row SCIP built is read back (columns, values, sides,
constant) and compared with the planned one before it is submitted (an aggregated variable, for one, makes SCIP build another row: not submitted).  After ``addCut`` SCIP does not scale or round the row (rows are
locked once in the LP, ``SCIProwLock``; ``SCIProwMakeIntegral`` runs only when a plugin asks); the only change that can still happen is that a
one-term row becomes a bound change by a float division, which ``float_row`` has made safe by lowering the right-hand side by ulps.  What no check
of the bridge reaches: the LP solver's own feasibility tolerance, and a Python program that opens the bridge's private attributes.

What the rows guarantee, exactly: SCIP's LP uses the bounds of its variables unwidened (the row is implied on the box widened by the kernel's ``beta``), and for
an integer variable SCIP installs ``ceil(q - feastol)`` (``floor(q + feastol)``) for a bound ``q`` from a one-term row.  Under ``feastol = TOL`` (what ``Plugin``
sets), for every point that the ACCEPTANCE accepts (the float pre-test ``|y - k| <= TOL`` for integer variables, then the exact certificate), that bound is at most
``k`` (at least ``k``), so the point stays within SCIP's own tolerance of it: ``K = ceil(fl(q - feastol))`` with ``q <= y <= k + TOL`` gives ``q - feastol <= k``
exactly, ``fl`` is monotone and ``fl(k) = k``.  A point of ``Feas`` in the 2^-20 inflation band beyond ``TOL`` (rejected by the float pre-test) is not covered.
"""
from __future__ import annotations

import contextlib
import math
import os
import re
import shutil
import tempfile
import time
import weakref
from dataclasses import dataclass, field
from fractions import Fraction
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np

from sea_plugin import LEAN_EXPECT_FIELDS
from sea_plugin.lean import frozen_individual, kernel_identity, process, float_cut_row, instance_text
from sea_plugin.lean.kernel_identity import GateError, LeanError
from sea_plugin.misdp import primal_certificate               # the kernel's constants (tolerances, beta)
from sea_plugin.misdp.lean_noop import Available, sepa_policy, zero_stats


NEG_TOL = 1e-9                                   # an eigenvalue below -NEG_TOL * max(1, largest |eigenvalue|) is negative
VIOL_TOL = 1e-9                                  # a cut counts as violated when rhs - a x > VIOL_TOL * (1 + |rhs|)
REQUEST_SECONDS = 60.0
EXPECT_FIELDS = tuple(sorted(LEAN_EXPECT_FIELDS))                # what the run records of its individual, in the order the refusals name the fields
DROPPED = float_cut_row.REASONS + ("duplicate", "changed_by_scip", "foreign")     # the FIXED reason codes of ``stats["dropped"]``: a cut that became no row is counted under exactly one of them


def hints(blocks: Sequence, x: np.ndarray, per_block: int) -> list:
    """Per PSD block the eigenpairs of S_k(x) with a negative eigenvalue, most negative first: ``[[(eigenvalue, vector), ...], ...]``.  The ONE
    function that computes what the individual is given: the Lean line's driver (``s03_evolve/lb/bound_worker.py``) and this bridge both call it."""
    out = []
    for blk in blocks:
        S = blk.assemble(x)
        w, V = np.linalg.eigh(0.5 * (S + S.T))
        thr = -NEG_TOL * max(1.0, float(np.abs(w).max()))
        out.append([(float(w[j]), V[:, j].tolist()) for j in range(min(per_block, w.size)) if w[j] < thr])
    return out


@dataclass(frozen=True)
class ExactCut:
    """One cut the individual proved: ``sum coef_i y_i >= rhs``.  Immutable.  ``issuer`` says which bridge, in which Lean process, proved it (None: made
    by hand): ``LeanBridge.add`` takes only the cuts its own ``cuts`` returned, unchanged."""
    index: int                                      # the kernel's index of the cut
    terms: Tuple[Tuple[int, Fraction], ...]         # ((variable index, coefficient), ...): sorted, no zero coefficient
    rhs: Fraction
    violation: float                                # rhs - coef . x at the point it was asked for (float; > 0 = cut off)
    issuer: object = field(default=None, repr=False, compare=False)

    @property
    def coef(self) -> dict:
        """``{variable index: Fraction}``, a new dict each time (changing it changes nothing)."""
        return dict(self.terms)


def _solver_numbers() -> Tuple[float, float]:
    """The solver side's feasibility tolerance and PSD zero threshold (what the kernel's ``Feas`` is relative to)."""
    from sea_plugin import TOL
    from sea_plugin.misdp import psd_checks
    return TOL, psd_checks.EPSILON


def _model_key(model):
    """What identifies the SCIP model of ``model`` (the model object, or the proxy of it that a plugin sees as ``self.model``): the address of its SCIP instance;
    for anything that has no ``to_ptr`` (a stand-in) the object itself; None for no model or one that is gone."""
    if model is None:
        return None
    from sea_plugin import libscip                      # here, not at the top: the Lean line imports this module (``hints``) and loads no libscip
    try:
        if getattr(model, "to_ptr", None) is None:
            return ("object", id(model))
        return ("scip", libscip.scip_ptr(model))
    except (ReferenceError, ValueError, AttributeError):
        return None


def _inside(path: str, root: str) -> bool:
    """Whether ``path`` is ``root`` or below it (real paths)."""
    path, root = os.path.realpath(path), os.path.realpath(root)
    return path == root or path.startswith(root.rstrip(os.sep) + os.sep)


def _remove(work: str) -> None:
    try:
        os.chmod(os.path.join(work, "build"), 0o755)             # the private module directory is read-only
    except OSError:
        pass
    shutil.rmtree(work, ignore_errors=True)


def _close(res: dict) -> None:
    """Stop the process and remove the work directory (what the finalizer of a bridge runs; ``res`` = {"proc", "work"}, nothing of the bridge itself)."""
    try:
        if res.get("proc") is not None:
            res["proc"].close()
    finally:
        _remove(res["work"])


_HEADER = tuple(re.compile(rb"^" + k + rb" ([0-9]+)$", re.M) for k in (b"n", b"rows", b"blocks"))


class LeanBridge:
    def __init__(self, inst, frozen_dir: str, spawn=None, tol: Optional[float] = None, zero: Optional[float] = None,
                 expect: Optional[dict] = None, model=None):
        """``inst``: the instance the model was built from.  The bridge keeps its OWN copy (``inst.private()``), made now: what the program does to
        the instance it holds changes nothing here.  ``tol`` / ``zero``: the solver's numbers (default: ``_solver_numbers()``, which is what a run uses;
        a different pair is for checks).  ``expect``: {manifest_sha, regen_sha, kernel_id} the run recorded (exactly these three; anything else is
        a mismatch); a frozen directory that differs is refused.  ``model``: the SCIP model the bridge belongs to (see the module docstring)."""
        self.expect, self.mismatch = expect, None
        self._model_key = _model_key(model)
        self._inst = inst.private() if hasattr(inst, "private") else inst
        self.dir, self.spawn = os.path.abspath(frozen_dir), spawn
        self.tol, self.zero = (tol, zero) if tol is not None and zero is not None else _solver_numbers()
        self.stats: Dict[str, object] = zero_stats()
        self.off: Optional[str] = None             # why the bridge switched itself off (None: on)
        self._proc = None
        self._seen: set = set()
        self.submitted: List[float_cut_row.FloatRow] = []   # the rows handed to SCIP so far (for inspection: a program or a check can test a point against them)
        self._manifest: Optional[dict] = None
        self._finalizer = None
        self._token, self._gen, self._issued = object(), 0, {}      # who issues cuts: this bridge, in this Lean process; {index: (terms, rhs)}

    @property
    def added(self) -> List[float_cut_row.FloatRow]:
        return self.submitted

    def _mine(self, model) -> bool:
        """Whether ``model`` is the model this bridge belongs to.  A bridge made without a model belongs to none and never takes one: it is inert."""
        key = _model_key(model)
        return key is not None and self._model_key == key

    # ------------------------------------------------------------------ the frozen individual
    def _check(self) -> Tuple[bool, str]:
        try:
            have = frozen_individual.load_manifest(self.dir)                              # read ONCE: the comparison with the record and the verification use this one
            lean = have.get("lean") or {}
            if not lean.get("project") or kernel_identity.toolchain_issues(lean.get("toolchain")):     # else the check would run `lake` itself, outside any spawn
                return False, "the manifest names no Lean project and no complete toolchain (an older freeze): freeze the individual again"
            if self.expect is not None:
                if not isinstance(self.expect, dict) or set(self.expect) != set(EXPECT_FIELDS):
                    self.mismatch = f"the record of the run names {sorted(self.expect) if isinstance(self.expect, dict) else type(self.expect).__name__}, not exactly {', '.join(EXPECT_FIELDS)}"
                    return False, self.mismatch
                diff = [k for k in EXPECT_FIELDS if have.get(k) != self.expect[k]]
                if diff:                                                       # before anything else, and before any Lean process
                    self.mismatch = f"the frozen individual {self.dir} is not the one the run recorded: {', '.join(diff)} differ"
                    return False, self.mismatch
            self._manifest = frozen_individual.frozen_ok(self.dir, tol=self.tol, zero=self.zero, manifest=have)
        except GateError as e:
            return False, str(e)
        except OSError as e:
            return False, f"{type(e).__name__}: {e}"
        if not shutil.which("bwrap"):
            return False, "bwrap (bubblewrap) is not installed: the Lean process runs only in its sandbox"
        return True, ""

    def available(self) -> Available:
        """``(True, "")`` when the frozen directory verifies now (no process is started), else ``(False, reason)``; a bridge that switched itself off
        says why.  The value is FALSY exactly when the source is unavailable (``if rt.lean.available():`` works), and it unpacks and indexes as the pair."""
        if self.off:
            return Available(False, self.off)
        return Available(*self._check())

    @staticmethod
    def _work_base(roots: Sequence[str]) -> str:
        """The directory the work directory will be made in: the temporary directory, which must not lie inside any of ``roots`` (decided BEFORE
        anything is created)."""
        base = tempfile.gettempdir()
        inside = [d for d in roots if d and _inside(base, d)]
        if inside:
            raise GateError(f"the temporary directory {base} is inside a read-only directory of the bridge ({', '.join(inside)}): set TMPDIR elsewhere")
        return base

    def _start(self) -> None:
        ok, why = self._check()                                            # BEFORE any Lean process: the frozen directory, the manifest, the kernel
        if not ok:
            raise GateError(why)
        m = self._manifest
        lean = m["lean"]
        tc = lean["toolchain"]
        base = self._work_base([self.dir, lean["project"], lean.get("toolchain_dir"), tc["elan"], *process.SYSTEM_RO, "/proc", "/dev"])
        module = frozen_individual.regen_bytes(self.dir, m)                           # read ONCE, hashed against the manifest: Lean gets exactly these bytes
        raw = instance_text.instance_text(self._inst, self.tol, self.zero).encode()
        work = tempfile.mkdtemp(prefix="sea_lean_", dir=base)
        res = {"proc": None, "work": work}
        self._finalizer = weakref.finalize(self, _close, res)              # BEFORE the process starts: a failed start leaves nothing
        try:
            build = os.path.join(work, "build")
            os.mkdir(build)
            module_path = os.path.join(build, process.MODULE)
            with open(module_path, "wb") as f:
                f.write(module)
            os.chmod(module_path, 0o444)
            os.chmod(build, 0o555)
            inst_path = os.path.join(work, "inst.txt")
            with open(inst_path, "wb") as f:
                f.write(raw)
            os.chmod(inst_path, 0o444)
            self._gen, self._issued = self._gen + 1, {}
            with (self.spawn() if self.spawn is not None else contextlib.nullcontext()):
                res["proc"] = process.LeanProc(build, inst_path, project=lean["project"], tc=tc, work_dir=work)
            self._proc = res["proc"]
            self._same_instance(raw)
            if kernel_identity.kernel_id(lean["project"], None, tc, fresh=True) != m["kernel_id"]:
                raise GateError("the trusted Lean project changed while the process started (the kernel id is not the one of the frozen individual)")
        except BaseException:
            self._finalizer()
            self._finalizer, self._proc = None, None
            raise

    def _same_instance(self, raw: bytes) -> None:
        """What the process loaded is the instance written: the ready line carries the sizes of the text, ``dump`` gives its bytes."""
        want = tuple(int(pattern.search(raw).group(1)) for pattern in _HEADER)
        if self._proc.shape != want:
            raise LeanError(f"the Lean process loaded an instance of (n, rows, blocks) = {self._proc.shape}, the text written has {want}")
        if self._proc.dump().encode() != raw:
            raise LeanError("the instance the Lean process holds is not the text that was written for it")

    def _fail(self, e: BaseException) -> None:
        self.stats["failures"] += 1                                         # type: ignore[operator]
        self.off = f"{type(e).__name__}: {e}"[:500]
        self.close()

    def close(self) -> None:
        if self._finalizer is not None:
            self._finalizer()
            self._finalizer = None
        self._proc = None
        self._gen, self._issued = self._gen + 1, {}                         # what was proved by the process that is gone is no longer accepted

    # ------------------------------------------------------------------ the cuts
    def _point(self, model, y) -> List[float]:
        if y is not None:
            return [float(v) for v in y]
        return [model.getSolVal(None, model.getTransformedVar(v)) for v in self._inst.y]

    def _issue(self, index: int, terms: tuple, rhs: Fraction, violation: float) -> ExactCut:
        """A cut that THIS bridge proved, in its current Lean process: it is entered in the register that ``add`` consults."""
        self._issued[index] = (terms, rhs)
        return ExactCut(index, terms, rhs, violation, (self._token, self._gen))

    def _ours(self, c) -> bool:
        iss = getattr(c, "issuer", None)
        return (isinstance(c, ExactCut) and isinstance(iss, tuple) and len(iss) == 2 and iss[0] is self._token and iss[1] == self._gen
                and self._issued.get(c.index) == (c.terms, c.rhs))

    def cuts(self, model, y=None, per_block: int = 8, time_limit: Optional[float] = None) -> List[ExactCut]:
        """The proved cuts at the point ``y`` (None: the model's current LP / relaxation point), the most violated first; ``[]`` when the bridge is
        off.  A Lean failure, a reply that is not what the protocol says, or a timeout switches the bridge off and returns ``[]``.  A point of the wrong
        length is a ``ValueError`` (the caller's mistake, not the individual's failure); a point with a non-finite coordinate gets no cuts."""
        if self.off:
            return []
        if self._model_key is None or ((model is not None or y is None) and not self._mine(model)):
            self._drop("foreign")                                           # another model than the one this bridge belongs to, or no model at all
            return []
        t0 = time.time()
        x = self._point(model, y)
        if len(x) != self._inst.n:
            raise ValueError(f"the point has {len(x)} coordinates, the instance {self._inst.n} variables")
        if not all(map(math.isfinite, x)):
            return []                                                       # nothing to ask at a point that is not a point
        eig = hints(self._inst.blocks, np.asarray(x, dtype=np.float64), per_block)
        try:
            if self._proc is None:
                self._start()
            raw = self._proc.cuts(x, eig, timeout=float(time_limit) if time_limit else REQUEST_SECONDS)
            out = []
            for index, coef, rhs in raw:
                terms = tuple(coef.items())
                viol = primal_certificate.float_or_inf(rhs) - sum(primal_certificate.float_or_inf(a) * x[i] for i, a in terms)
                out.append(self._issue(index, terms, rhs, viol if math.isfinite(viol) or viol > 0 else 0.0))
        except Exception as e:                                              # noqa: BLE001  a failure of the Lean side of any kind: the bridge is off
            self._fail(e)
            self.stats["seconds"] += time.time() - t0                       # type: ignore[operator]
            return []
        out.sort(key=lambda c: -c.violation)
        self.stats["calls"] += 1                                            # type: ignore[operator]
        self.stats["cuts"] += len(out)                                      # type: ignore[operator]
        self.stats["seconds"] += time.time() - t0                           # type: ignore[operator]
        return out

    @staticmethod
    def _box(model, tv, tol_b) -> Tuple[float, float]:
        """The global bounds of the transformed variable, widened by the kernel's ``beta`` for the exact relaxed-side tolerance ``tol_b`` (exactly) and rounded OUTWARD to floats."""
        inf = model.infinity()
        lo, hi = tv.getLbGlobal(), tv.getUbGlobal()
        if lo <= -inf:
            flo = -math.inf
        else:
            q = primal_certificate.side(tol_b, Fraction(lo), True)
            flo = float_cut_row.float_below(q)
            flo = -math.inf if flo is None else flo
        if hi >= inf:
            fhi = math.inf
        else:
            q = primal_certificate.side(tol_b, Fraction(hi), False)
            fhi = primal_certificate.float_above(q)
        return flo, fhi

    def _drop(self, why: str) -> None:
        d = self.stats["dropped"]
        d[why] = d.get(why, 0) + 1                                          # type: ignore[union-attr]

    @staticmethod
    def _as_planned(model, r, row: float_cut_row.FloatRow, tvs: dict) -> bool:
        """Whether the row SCIP built (read back: its columns, coefficients, sides and constant) is the planned ``row`` and nothing else."""
        try:
            cols = r.getCols()
            got = {c.getVar().getIndex(): v for c, v in zip(cols, r.getVals())}
            want = {tvs[i].getIndex(): a for i, a in zip(row.idx, row.coef)}
            return (len(cols) == len(want) == len(row.idx) and got == want and r.getLhs() == row.rhs and r.getRhs() >= model.infinity()
                    and r.getConstant() == 0.0)
        except Exception:                                                   # noqa: BLE001  a row that cannot be read back is not submitted
            return False

    def add(self, model, cuts: Sequence[ExactCut], owner=None) -> Tuple[int, bool]:
        """Add the cuts of ``cuts()`` as global removable rows (owner: the calling ``Sepa``; otherwise the rows have no owner).  Returns ``(rows submitted,
        infeasible)``: ``infeasible`` is True when a row with no term left has a right-hand side above SCIP's tolerance (the proved cut says the node is
        empty).  A cut that was not proved by this bridge in its current process, one that cannot be turned into a row without an assumption (a free
        variable, a non-finite number, nothing left), one that is already in, and one whose row SCIP does not store as planned is counted in
        ``stats["dropped"]`` by reason.  A row counts (``stats["rows"]``, ``submitted``, the duplicate register) only after ``addCut`` took it."""
        from sea_plugin.misdp.psd_handler import fill_row, new_row           # here, not at the top: it loads pyscipopt, which the Lean line (``hints``) does not
        if self.off:
            return 0, False                                                 # a bridge that is off does nothing
        if not self._mine(model):                                           # no row, and never "the node is empty", for a model that is not this bridge's
            for _ in cuts:
                self._drop("foreign")
            return 0, False
        feastol, eps = model.getParam("numerics/feastol"), model.epsilon()
        tol_b, added, infeasible = None, 0, False                           # tol_b: the exact relaxed-side tolerance, made at the first term that needs a box
        for c in cuts:
            if not self._ours(c):
                self._drop("foreign")
                continue
            terms = {i: a for i, a in c.terms if a}
            tvs = {i: model.getTransformedVar(self._inst.y[i]) for i in terms}
            if tol_b is None and tvs:
                tol_b = primal_certificate.tolerances(self.tol)[0]
            box = {i: self._box(model, tv, tol_b) for i, tv in tvs.items()}
            lo, hi = {i: b[0] for i, b in box.items()}, {i: b[1] for i, b in box.items()}
            fixed = {i for i, tv in tvs.items() if tv.getStatus() == "FIXED"}          # SCIP puts such a term into the row constant: the box pays for it instead
            row, why = float_cut_row.float_row(terms, c.rhs, lo, hi, feastol * max(1.0, abs(primal_certificate.float_or_inf(c.rhs))), drop=2.0 * eps, absorb=fixed,
                                      cond=feastol / 16.0)          # type: ignore[arg-type]
            if row is None:
                self._drop(why)
                continue
            if row.infeasible:
                infeasible = True
                continue
            if row.key in self._seen:
                self._drop("duplicate")
                continue
            r = new_row(model, owner, f"sea_lean{c.index}_{self.stats['rows']}", row.rhs)
            try:
                fill_row(model, r, ((tvs[i], a) for i, a in zip(row.idx, row.coef)))
                if not self._as_planned(model, r, row, tvs):
                    self._drop("changed_by_scip")
                    continue
                infeasible = model.addCut(r) or infeasible
                self._seen.add(row.key)
                self.submitted.append(row)
                self.stats["rows"] += 1                                     # type: ignore[operator]
                added += 1
            finally:
                model.releaseRow(r)
        return added, infeasible

    # ------------------------------------------------------------------ the fixed separator
    def sepa(self, freq: int = 1, maxdepth: int = 0, rounds: int = 1, max_cuts: int = 50, per_block: int = 8, time_limit: Optional[float] = None):
        """The FIXED separator (a ``pyscipopt.Sepa``): asks the individual for cuts at the LP point and adds the violated ones.  Root only by default
        (``maxdepth`` 0); ``rounds`` calls per node at most, ``max_cuts`` rows per call at most (the most violated first); ``freq`` is SCIP's calling
        frequency, which the program passes to ``model.includeSepa`` (``sepa.policy["freq"]``).  No back-off of its own: only the bridge's switch-off
        after a Lean failure."""
        from pyscipopt import SCIP_RESULT, Sepa
        bridge = self
        policy = sepa_policy(freq, maxdepth, rounds, max_cuts, per_block)

        class LeanSepa(Sepa):
            def __init__(self):
                super().__init__()
                self.policy = policy
                self._rounds: Dict[int, int] = {}

            def sepaexeclp(self):
                m = self.model
                if bridge.off or m.getDepth() > policy["maxdepth"]:
                    return {"result": SCIP_RESULT.DIDNOTRUN}
                if not bridge._mine(m):                                     # included in a model that is not the bridge's: nothing is asked, nothing is added
                    bridge._drop("foreign")
                    return {"result": SCIP_RESULT.DIDNOTRUN}
                node = m.getCurrentNode().getNumber()
                if self._rounds.get(node, 0) >= policy["rounds"]:
                    return {"result": SCIP_RESULT.DIDNOTRUN}
                self._rounds[node] = self._rounds.get(node, 0) + 1
                cuts = [c for c in bridge.cuts(m, per_block=policy["per_block"], time_limit=time_limit)
                        if c.violation > VIOL_TOL * (1.0 + abs(primal_certificate.float_or_inf(c.rhs)))][:policy["max_cuts"]]
                if not cuts:
                    return {"result": SCIP_RESULT.DIDNOTFIND}
                added, infeasible = bridge.add(m, cuts, owner=self)
                if infeasible:
                    return {"result": SCIP_RESULT.CUTOFF}
                return {"result": SCIP_RESULT.SEPARATED if added else SCIP_RESULT.DIDNOTFIND}

        return LeanSepa()
