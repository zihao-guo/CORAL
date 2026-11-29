"""Loading a program and the misuse guard around it.

A program is a Python module with a top-level ``register(model, inst, rt)`` (exactly three parameters).  It may import anything
(pyscipopt, numpy, scipy, scs, clarabel, ...).  ``static_check`` is the whole static test: the code compiles and defines that
function.  ``lint`` checks the loaded module: a ``pyscipopt.Branchrule`` subclass must define ``branchexeclp``,
``branchexecext`` and ``branchexecps`` (SCIP calls all three; PySCIPOpt's defaults raise).

``install_guard`` adds an audit hook that refuses, from frames of the program file only, opening a path outside the work
directory, the instance file, the library directories and the ``readable`` directories (writing anywhere but the work directory), and starting
a process.  ``readable``: what the plugin reads on the program's behalf, read-only for everyone: the plugin's own sources (the kernel id hashes them), the frozen Lean individual (environment variable
``SEA_LEAN_INDIVIDUAL``) and more directories (``SEA_READ_DIRS``, ``os.pathsep``-separated: the Lean kernel project, the toolchain).  A frame of the
program anywhere on the stack counts: a plugin function that the program calls is judged as the program is, so the plugin's own reads of those
directories need them listed, and its own process starts go through ``runtime_spawn``.
It is a misuse guard, not a sandbox: what a program does is verified by the parent (``verify_result``).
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

import sea_plugin

ENTRY = "register"
BLOCKED_MODULES = ("gurobipy",)
FRAMEWORK = (*sea_plugin.FRAMEWORK, "alternate")      # a program may import ``sea_plugin``, not these
IMPORTERS = ("import_module", "__import__")
_GUARD = {"allow_spawn": False, "installed": False}
MUTATE_EVENTS = {"os.rename": (0, 1), "os.remove": (0,), "os.mkdir": (0,), "os.rmdir": (0,)}     # event -> the positions of its path arguments
SPAWN_EVENTS = ("subprocess.Popen", "os.system", "os.exec", "os.posix_spawn", "os.spawn", "os.fork", "pty.spawn")


def framework_import(tree) -> Optional[str]:
    """The first framework package that the program imports (a literal ``import`` / ``from`` / ``import_module("...")``), or None.  A name that is
    computed at run time is not seen."""
    for node in ast.walk(tree):
        names = ()
        if isinstance(node, ast.Import):
            names = (a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom) and not node.level:
            names = (node.module,)
        elif isinstance(node, ast.Call):
            fn = node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", "")
            if fn in IMPORTERS:
                names = (a.value for a in node.args if isinstance(a, ast.Constant) and isinstance(a.value, str))
        for name in names:
            if name.split(".", 1)[0] in FRAMEWORK:
                return name
    return None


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
            if not (n == 3 and not a.vararg and not a.kwonlyargs):
                return "register_signature", f"`{ENTRY}` must take exactly three parameters (model, inst, rt); it takes {n}"
            bad = framework_import(tree)
            if bad:
                return "import_error", (f"ImportError: the program imports `{bad}`, a package of the evolution framework; a plugin must run without the "
                                        f"framework (it may import sea_plugin)")
            return None, ""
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
    if p.is_relative_to(_GUARD["work"]):
        return True
    write = (isinstance(mode, str) and any(c in mode for c in "wax+")) or (
        isinstance(flags, int) and bool(flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND)))
    return not write and (p == _GUARD["instance"] or any(p.is_relative_to(d) for d in _GUARD["libs"]))


def _hook(event: str, args) -> None:
    if event == "open":
        if _from_program() and not _open_ok(*args):
            raise PermissionError(f"a program may not open {args[0]!r} (only its work directory, the instance and libraries)")
    elif event.startswith(SPAWN_EVENTS) and not _GUARD["allow_spawn"] and _from_program():
        raise PermissionError("a program may not start processes")
    elif event in MUTATE_EVENTS and _from_program():
        for i in MUTATE_EVENTS[event]:
            if isinstance(args[i], (str, bytes, os.PathLike)) and not _real(args[i]).is_relative_to(_GUARD["work"]):
                raise PermissionError(f"a program may not change {args[i]!r} (only its work directory)")


def install_guard(program_path: str, instance_path: str, work_dir: str, readable) -> None:
    work = _real(work_dir)
    reads = [(d, _real(d)) for d in readable if d]
    for d, real in reads:                                           # a read-only directory and the work directory are disjoint: the work directory is writable
        if work.is_relative_to(real) or real.is_relative_to(work):
            raise ValueError(f"the work directory {work_dir} and the read-only directory {d} contain one another")
    paths = sysconfig.get_paths()
    libs = {paths[k] for k in ("stdlib", "platstdlib", "purelib", "platlib") if paths.get(k)} | set(site.getsitepackages())
    _GUARD.update(files={program_path, os.path.realpath(program_path)}, instance=_real(instance_path), work=work,
                  libs=tuple(_real(p) for p in libs) + tuple(real for _, real in reads))
    work_path = str(work)
    os.environ["TMPDIR"] = work_path
    import tempfile
    tempfile.tempdir = work_path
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
