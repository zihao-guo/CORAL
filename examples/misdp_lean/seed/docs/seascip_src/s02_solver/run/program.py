"""Loading a program and the misuse guard around it.

A program is a Python module with a top-level ``register(model, inst, rt)`` (exactly three parameters).  It may import anything
(pyscipopt, numpy, scipy, scs, clarabel, ...).  ``static_check`` is the whole static test: the code compiles and defines that
function.  ``lint`` checks the loaded module: a ``pyscipopt.Branchrule`` subclass must define ``branchexeclp``,
``branchexecext`` and ``branchexecps`` (SCIP calls all three; PySCIPOpt's defaults raise).

``install_guard`` adds an audit hook that refuses, from frames of the program file only, opening a path outside the work
directory, the instance file and the library directories (writing anywhere but the work directory), and starting a process.
It is a misuse guard, not a sandbox: what a program does is verified by the parent (``report.verify``).
No other optimizer may run at run time: ``BLOCKED_MODULES`` (gurobipy) are set to None in ``sys.modules`` before the program
loads, so importing them raises ImportError (there is no general import allow-list).
"""
from __future__ import annotations

import ast
import contextlib
import os
import site
import sys
import sysconfig
import types
from pathlib import Path
from typing import Optional, Tuple

ENTRY = "register"
BLOCKED_MODULES = ("gurobipy",)
_GUARD = {"files": set(), "work": None, "instance": None, "libs": (), "allow_spawn": False, "installed": False}
SPAWN_EVENTS = ("subprocess.Popen", "os.system", "os.exec", "os.posix_spawn", "os.spawn", "os.fork", "os.forkpty", "pty.spawn")


def static_check(code: str) -> Tuple[Optional[str], str]:
    """(failure class, message) or (None, "")."""
    try:
        tree = ast.parse(code)
    except SyntaxError as e:
        return "syntax", f"{type(e).__name__}: {e}"
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name == ENTRY:
            a = node.args
            n = len(a.posonlyargs) + len(a.args)
            if n == 3 and not a.vararg and not a.kwonlyargs:
                return None, ""
            return "register_signature", f"`{ENTRY}` must take exactly three parameters (model, inst, rt); it takes {n}"
    return "register_signature", f"the program defines no top-level `{ENTRY}(model, inst, rt)`"


def load(code: str, path: str) -> types.ModuleType:
    for name in BLOCKED_MODULES:
        sys.modules[name] = None                                    # import raises ImportError
    mod = types.ModuleType("sea_program")
    mod.__file__ = path
    exec(compile(code, path, "exec"), mod.__dict__)
    return mod


def lint(mod: types.ModuleType) -> Optional[str]:
    from pyscipopt.scip import Branchrule
    for name, obj in vars(mod).items():
        if isinstance(obj, type) and issubclass(obj, Branchrule) and obj is not Branchrule:
            missing = [m for m in ("branchexeclp", "branchexecext", "branchexecps") if getattr(obj, m) is getattr(Branchrule, m)]
            if missing:
                return f"Branchrule subclass {name} does not define {', '.join(missing)} (SCIP calls all three)"
    return None


# --------------------------------------------------------------------------------------------------- the guard

def _real(p) -> Path:
    return Path(os.path.realpath(os.fsdecode(p)))


def _inside(p: Path, d: Path) -> bool:
    return p == d or d in p.parents


def _from_program() -> bool:
    f = sys._getframe(2)
    while f is not None:
        if f.f_code.co_filename in _GUARD["files"]:
            return True
        f = f.f_back
    return False


def _open_ok(path, mode, flags) -> bool:
    if isinstance(path, int):
        return True
    if not isinstance(path, (str, bytes, os.PathLike)):
        return False
    p = _real(path)
    if _inside(p, _GUARD["work"]):
        return True
    write = (isinstance(mode, str) and any(c in mode for c in "wax+")) or (
        isinstance(flags, int) and bool(flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND)))
    return not write and (p == _GUARD["instance"] or any(_inside(p, d) for d in _GUARD["libs"]))


def _hook(event: str, args) -> None:
    if event == "open":
        if _from_program() and not _open_ok(*args):
            raise PermissionError(f"a program may not open {args[0]!r} (only its work directory, the instance and libraries)")
    elif event.startswith(SPAWN_EVENTS) and not _GUARD["allow_spawn"] and _from_program():
        raise PermissionError("a program may not start processes")


def install_guard(program_path: str, instance_path: str, work_dir: str) -> None:
    paths = sysconfig.get_paths()
    libs = {paths[k] for k in ("stdlib", "platstdlib", "purelib", "platlib") if paths.get(k)} | set(site.getsitepackages())
    _GUARD.update(files={program_path, os.path.realpath(program_path)}, instance=_real(instance_path), work=_real(work_dir),
                  libs=tuple(_real(p) for p in libs))
    os.environ["TMPDIR"] = str(_GUARD["work"])
    import tempfile
    tempfile.tempdir = str(_GUARD["work"])
    if not _GUARD["installed"]:
        sys.addaudithook(_hook)
        _GUARD["installed"] = True


@contextlib.contextmanager
def runtime_spawn():
    """The runtime starting one of its own processes (a problem type's helper) while a program frame is on the stack."""
    _GUARD["allow_spawn"] = True
    try:
        yield
    finally:
        _GUARD["allow_spawn"] = False
