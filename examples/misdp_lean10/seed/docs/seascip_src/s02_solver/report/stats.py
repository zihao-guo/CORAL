"""Per-plugin statistics from SCIP itself (``writeStatisticsJson``): calls and time of every plugin the program added, and of
the runtime's own constraint handlers.  The full JSON stays in the work directory."""
from __future__ import annotations

import json

# kind (capi.PLUGIN_KINDS) -> (statistics section, sub-key holding the plugins, calls field, time field)
SECTIONS = {"Heur": ("heuristics", "plugins", "calls", "time"), "Sepa": ("separator", "plugins", "calls", "exec_time"),
            "Prop": ("propagator", "plugins", "calls", "total_time"), "Branchrule": ("branchrules", "plugins", None, "time"),
            "Relax": ("relaxator", "relaxators", "calls", "time"), "Conshdlr": ("constraint", "plugins", None, None)}


def plugin_stats(model, path: str, program_plugins: dict, handlers: tuple) -> list:
    """[{name, type, calls, time_s}] for the program's plugins and the runtime's ``handlers``; [] when SCIP cannot write its statistics."""
    try:
        model.writeStatisticsJson(path)
        with open(path) as f:
            st = json.load(f)
    except Exception:                                              # noqa: BLE001  statistics are diagnostics only
        return []
    want = {(k, n) for k, names in program_plugins.items() for n in names} | {("Conshdlr", n) for n in handlers}
    out = []
    for kind, name in sorted(want):
        if kind not in SECTIONS:
            out.append({"name": name, "type": kind, "calls": None, "time_s": None})
            continue
        sec, sub, calls_key, time_key = SECTIONS[kind]
        d = ((st.get(sec) or {}).get(sub) or {}).get(name) or {}
        if kind == "Branchrule":
            calls = sum(int(d.get(f) or 0) for f in ("nlpcalls", "nexterncalls", "npscalls"))
        elif kind == "Conshdlr":
            calls = sum(int(d.get(f) or 0) for f in ("separation_calls", "propagation_calls", "enforcement_lp_calls",
                                                       "enforcement_relax_calls", "enforcement_ps_calls", "check_calls"))
            d = dict(d, time=((st.get("constiming") or {}).get("plugins") or {}).get(name, {}).get("total_time"))
            time_key = "time"
        else:
            calls = d.get(calls_key)
        out.append({"name": name, "type": kind, "calls": calls, "time_s": d.get(time_key)})
    return out
