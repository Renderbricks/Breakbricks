"""The connection points of LDraw parts: where a part has studs, holes, pins, clips ... (data/points.json.gz).

Derived from the LDCad Shadow Library by tools/build_points.py; source and licence in data/NOTICE.md."""
import gzip
import json
from typing import NamedTuple


class PartPoint(NamedTuple):
    start: tuple                # LDU, the part's LDraw frame: one end of the connection's axis
    axis: tuple                 # unit vector from there
    length: float               # LDU along the axis; 0 for shapes without one
    connector: tuple            # what ldraw_snap.Point.connector() returns: (kind, gender, shapes, group)
    kind: str                   # SNAP_CYL, SNAP_CLP, SNAP_FGR, SNAP_GEN, SNAP_SPH
    gender: str                 # M, F


def encode(connector):
    """A connector for JSON: its set of shapes as a sorted list"""
    kind, gender, shapes, group = connector
    return [kind, gender, sorted([variant, radius] for variant, radius in shapes), group]


def decode(value):
    kind, gender, shapes, group = value
    return kind, gender, frozenset((variant, radius) for variant, radius in shapes), group


def _read(path):
    with gzip.open(path, "rt", encoding="utf-8") as handle:
        return json.load(handle)


def source(path):
    """Where the table comes from: names, commits, licence"""
    return _read(path)["_source"]


def load(path, names=None):
    """{LDraw file name: [PartPoint]}, of these names only if given; a name without points is left out. Many parts have
    the points of another one (prints, "~Moved to"): the file only names it"""
    data = _read(path)
    rows_of, same = data["parts"], data.get("same", {})
    names = [*rows_of, *same] if names is None else set(names)
    connectors = [decode(value) for value in data["connectors"]]
    out = {}
    for name in names:
        rows = rows_of.get(same.get(name, name))
        if rows is None:
            continue
        out[name] = [PartPoint(tuple(row[0:3]), tuple(row[3:6]), row[6], connectors[row[7]], connectors[row[7]][0],
                               connectors[row[7]][1]) for row in rows]
    return out
