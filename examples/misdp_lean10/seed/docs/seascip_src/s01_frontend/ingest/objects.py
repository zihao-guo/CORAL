"""Constraint object representation and ordered instance objects."""
from __future__ import annotations
from dataclasses import dataclass, field
from typing import Any, List

@dataclass
class ConeObject:
    """One constraint object of an instance: ``id`` is its position in id order, ``kind`` the registry key,
    ``index`` its position within its own kind's native list (PSD: index into ``inst.blocks``), ``data`` the payload."""
    id: int
    kind: str
    index: int
    data: Any = field(default=None, repr=False)
    # One class for the IR and the registry: ``cols`` = sorted global variable indices the object
    # touches (None = unknown), ``source`` = provenance string ('PSDCON[3]', 'CON[10:14] Q'), ``ordinal`` = index within
    # its own kind (-1 = unset; PSD: == block index == ``index``).  ``kind`` is the REGISTRY key: PSD objects keep kind
    # 'psd' (the IR/support-table name is 'psd_block', see ir.canon_kind).
    cols: Any = field(default=None, repr=False)
    source: str = ""
    ordinal: int = -1


def objects_of(inst: Any) -> List[ConeObject]:
    """Constraint objects of ``inst`` in id order.  Instances without an ``objects`` attribute (the current
    ``cbf.MISDPInstance``) get one synthesised ``psd`` object per block, id == block index."""
    objs = getattr(inst, "objects", None)
    if objs is not None:
        return list(objs)
    return [ConeObject(k, "psd", k, blk) for k, blk in enumerate(inst.blocks)]
