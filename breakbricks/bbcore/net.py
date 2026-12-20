"""The break net: which part of a model hangs on which, how and where. Start reading at build().

Two parts are connected where two fitting connection points lie on one axis and overlap. The points come from the
table (points.py), their places from the .zmbx and the measured list; nothing is read from the meshes."""
import json
from dataclasses import dataclass

import numpy as np

from .constants import KIND

# origin of these five: the run of 13.12.2026 (measure.py in _CLAUDE_/runs/261213_mb_connections), 11 models, LDU
SAMPLE_STEP = 4.0                   # points along a connection's axis, at most this far apart
NEAR = 3.2                          # two connections are looked at when such points come this close
PARALLEL = 0.995                    # |cosine| of the two axes
LATERAL = 1.5                       # distance of the second connection's start from the first one's axis
OVERLAP = 1.0                       # common length along the axis
LDU_TO_MM = np.array([0.4, -0.4, -0.4])     # LDraw is Y down: 180 degrees about X (mb_to_ldraw.py)


@dataclass(frozen=True)
class Net:
    n_parts: int
    pairs: np.ndarray               # (m, 2) int32, first < second; one row per part pair and kind, sorted
    kind: np.ndarray                # (m,) uint8, index into constants.KIND
    count: np.ndarray               # (m,) uint16, connections of this row (a 2x4 on a 2x4: its studs and tubes)
    position: np.ndarray            # (m, 3) float32, model space mm: middle of these connections
    way: np.ndarray                 # (m, 3) float32, model space: the way the second part comes off the first, mean of
                                    # the connections' unit vectors; length 0: none known
    reason: np.ndarray              # (n_parts,) uint8: 0 has data, 1 flexible, 2 no LDraw part, 3 no connection data


def near_pairs(points, reach):
    """(k, 2) index pairs i < j of points at most reach apart: a grid of cells, each compared with its neighbours"""
    if len(points) < 2:
        return np.empty((0, 2), np.int64)
    cell = np.floor(points / reach).astype(np.int64)
    cell -= cell.min(0) - 1
    size = cell.max(0) + 2
    key = (cell[:, 0] * size[1] + cell[:, 1]) * size[2] + cell[:, 2]
    order = np.argsort(key, kind="stable")
    keys = key[order]
    found = []
    for x in (-1, 0, 1):
        for y in (-1, 0, 1):
            for z in (-1, 0, 1):
                step = (x * size[1] + y) * size[2] + z
                if step < 0:
                    continue                                    # the opposite neighbour finds this pair
                first = np.searchsorted(keys, keys + step, "left")
                last = np.searchsorted(keys, keys + step, "right")
                if step == 0:
                    first = np.arange(len(keys)) + 1            # inside a cell: each pair once
                n = np.maximum(last - first, 0)
                a = np.repeat(np.arange(len(keys)), n)
                b = np.arange(n.sum()) - np.repeat(np.cumsum(n) - n, n) + np.repeat(first, n)
                a, b = order[a], order[b]
                close = ((points[a] - points[b]) ** 2).sum(1) <= reach * reach
                found.append(np.stack([np.minimum(a, b)[close], np.maximum(a, b)[close]], 1))
    return np.concatenate(found)


def label(kind_a, kind_b, connector_a, connector_b):
    """Index into KIND for two connections that fit"""
    kinds = {kind_a, kind_b}
    if "SNAP_CLP" in kinds:
        return KIND.index("clip")
    if kinds == {"SNAP_FGR"}:
        return KIND.index("hinge")
    if kinds == {"SNAP_GEN"}:
        return KIND.index("other")
    male = connector_a if connector_a[1] == "M" else connector_b
    if "A" in {shape[0] for shape in male[2]}:
        return KIND.index("axle")
    return KIND.index("stud" if {shape[1] for shape in male[2]} == {6.0} else "pin/bar")


def link_rows(owner, start, axis, length, connector, kind, fits):
    """All connection points of a model in LDU model space -> (pairs, kind, count, position, way), both in LDU"""
    steps = np.maximum(1, (length // SAMPLE_STEP).astype(np.int64) + 1)
    of = np.repeat(np.arange(len(owner)), steps + 1)
    at = np.arange(len(of)) - np.repeat(np.cumsum(steps + 1) - (steps + 1), steps + 1)
    samples = start[of] + axis[of] * (length[of] * at / steps[of])[:, None]
    near = of[near_pairs(samples, NEAR)]
    near.sort(axis=1)
    near = np.unique(near, axis=0)
    near = near[owner[near[:, 0]] != owner[near[:, 1]]]
    # what fits is asked once per pair of connector types
    types = {}
    code = np.array([types.setdefault((c, k), len(types)) for c, k in zip(connector, kind, strict=True)], np.int64)
    names = list(types)
    both = code[near[:, 0]] * len(names) + code[near[:, 1]]
    asked, back = np.unique(both, return_inverse=True)
    pairs_of_types = [(names[v // len(names)], names[v % len(names)]) for v in asked]
    good = np.array([fits(a[0], b[0]) for a, b in pairs_of_types], bool)
    free = np.array([a[1] == "SNAP_GEN" and b[1] == "SNAP_GEN" for a, b in pairs_of_types], bool)
    named = np.array([label(a[1], b[1], a[0], b[0]) if ok else 0
                      for (a, b), ok in zip(pairs_of_types, good, strict=True)], np.int64)
    back = back.reshape(-1)
    keep = good[back] if len(asked) else np.zeros(0, bool)
    near, back = near[keep], back[keep]
    i, j = near[:, 0], near[:, 1]
    # one axis, overlapping: measured along the first connection
    between = start[j] - start[i]
    along = (between * axis[i]).sum(1)
    lateral = np.linalg.norm(between - axis[i] * along[:, None], axis=1)
    other = along + (axis[j] * axis[i]).sum(1) * length[j]
    low, high = np.maximum(0, np.minimum(along, other)), np.minimum(length[i], np.maximum(along, other))
    generic = free[back] if len(asked) else np.zeros(0, bool)
    ok = generic | ((np.abs((axis[i] * axis[j]).sum(1)) >= PARALLEL) & (lateral <= LATERAL) & (high - low >= OVERLAP))
    middle = np.where(generic[:, None], (start[i] + start[j]) / 2, start[i] + axis[i] * ((low + high) / 2)[:, None])
    i, j, middle = i[ok], j[ok], middle[ok]
    a, b = np.minimum(owner[i], owner[j]), np.maximum(owner[i], owner[j])
    rows, row, count = np.unique(np.stack([a, b, named[back[ok]]], 1) if ok.any() else np.empty((0, 3), np.int64),
                                 axis=0, return_inverse=True, return_counts=True)
    # a male point's axis leads out of its part, so along it the other part comes off
    first, second = np.where(owner[i] == a, i, j), np.where(owner[i] == a, j, i)
    male = np.array([c[1] == "M" for c in connector], bool)
    off = np.where(male[first][:, None], axis[first], -axis[second])
    position, way = np.zeros((len(rows), 3)), np.zeros((len(rows), 3))
    np.add.at(position, row.reshape(-1), middle)
    np.add.at(way, row.reshape(-1), off)
    many = np.maximum(count, 1)[:, None]
    return (rows[:, :2].astype(np.int32), rows[:, 2].astype(np.uint8), count.astype(np.uint16),
            (position / many).astype(np.float32), (way / many).astype(np.float32))


def placed_points(scene, parts, table):
    """Every connection point of the model in LDU model space, and why a part has none. Returns
    (owner, start, axis, length, connector, kind), reason"""
    from_ldraw = _placements(scene, parts)
    reason = np.zeros(len(scene["parts"]), np.uint8)
    owner, start, axis, length, connector, kind = [], [], [], [], [], []
    for i, (name, rotation, offset, why) in enumerate(from_ldraw):
        found = table.get(name) if not why else None
        reason[i] = why or (0 if found else 3)
        for p in found or ():
            owner.append(i)
            start.append(rotation @ p.start + offset)
            axis.append(rotation @ p.axis)
            length.append(p.length)
            connector.append(p.connector)
            kind.append(p.kind)
    arrays = (np.array(owner, np.int64), np.array(start, float).reshape(-1, 3), np.array(axis, float).reshape(-1, 3),
              np.array(length, float), connector, kind)
    return arrays, reason


def _placements(scene, parts):
    """Per part: LDraw file, rotation and offset of its line in LDU, reason (0: it has one)"""
    from . import _vendor
    convert, ldraw_file = _vendor.load("mb_to_ldraw"), _vendor.load("ldraw_file")
    for part in scene["parts"]:
        if convert.is_flexible(part):
            yield None, None, None, 1
            continue
        entry = parts.get(convert.geometry_of(scene, part))
        if not entry or not entry.get("ldraw"):
            yield None, None, None, 2
            continue
        numbers = [float(v) for v in convert.line(part["matrix"], entry, "16").split()[2:14]]
        m = np.array(ldraw_file.matrix_of(numbers), float)
        yield entry["ldraw"], m[:3, :3], m[:3, 3], 0


def build(scene, parts, table, fits):
    """The net of a .zmbx scene (zmbx.read_scene), with the measured list (mb_to_ldraw.read_list) and the point table"""
    segments, reason = placed_points(scene, parts, table)
    return linked(len(scene["parts"]), segments, reason, fits)


def linked(n, segments, reason, fits):
    """The net in model space of n parts, from all their connection points in LDU (placed_points)"""
    if not len(segments[0]):
        return Net(n, np.empty((0, 2), np.int32), np.empty(0, np.uint8), np.empty(0, np.uint16),
                   np.empty((0, 3), np.float32), np.empty((0, 3), np.float32), reason)
    pairs, kinds, count, position, way = link_rows(*segments, fits)
    return Net(n, pairs, kinds, count, (position * LDU_TO_MM).astype(np.float32),
               (way * np.sign(LDU_TO_MM)).astype(np.float32), reason)


def components(n_parts, pairs):
    """(n,) int32: the group of every part, groups numbered by their smallest member"""
    parent = np.arange(n_parts)
    a, b = (pairs[:, 0], pairs[:, 1]) if len(pairs) else (np.empty(0, np.int64),) * 2
    while True:                                                 # every part takes the smallest label it can reach
        low = np.minimum(parent[a], parent[b])
        new = parent.copy()
        np.minimum.at(new, parent[a], low)
        np.minimum.at(new, parent[b], low)
        while (new != new[new]).any():
            new = new[new]
        if (new == parent).all():
            return np.unique(parent, return_inverse=True)[1].reshape(-1).astype(np.int32)
        parent = new


def touching(box_min, box_max, tol):
    """Axis-aligned boxes (n, 3) that touch or overlap within tol -> pairs (k, 2), overlap volume (k,), centre (k, 3)"""
    low, high = box_min - tol / 2, box_max + tol / 2
    order = np.argsort(low[:, 0])
    starts = low[order, 0]
    ends = np.searchsorted(starts, high[order, 0], "right")
    n = np.maximum(ends - np.arange(len(order)) - 1, 0)
    a = np.repeat(np.arange(len(order)), n)
    b = np.arange(n.sum()) - np.repeat(np.cumsum(n) - n, n) + a + 1
    a, b = order[a], order[b]
    bottom, top = np.maximum(low[a], low[b]), np.minimum(high[a], high[b])
    ok = (top >= bottom).all(1)
    a, b, bottom, top = a[ok], b[ok], bottom[ok], top[ok]
    pairs = np.stack([np.minimum(a, b), np.maximum(a, b)], 1)
    return pairs, (top - bottom).prod(1), (top + bottom) / 2


def fasten(n_parts, pairs, touch_pairs, touch_volume, largest=None):
    """Indices into touch_pairs: the contacts that hold loose groups, the largest overlap first, each only where it
    joins two groups that are still apart. largest: at least one of the two must have no more parts than this."""
    parent = components(n_parts, np.asarray(pairs)).tolist()
    size = np.bincount(parent, minlength=n_parts).tolist()

    def root(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    of = list(parent)                                           # group number per part; below, groups are merged
    parent = list(range(n_parts))
    taken = []
    for k in np.argsort(-np.asarray(touch_volume), kind="stable"):
        a, b = root(of[touch_pairs[k][0]]), root(of[touch_pairs[k][1]])
        if a == b or (largest is not None and min(size[a], size[b]) > largest):
            continue
        a, b = min(a, b), max(a, b)
        parent[b] = a
        size[a] += size[b]
        taken.append(int(k))
    return np.array(sorted(taken), np.int64)


def with_fastened(net, pairs, position):
    """The net with further rows of kind "fastened\""""
    pairs = np.sort(np.asarray(pairs, np.int32).reshape(-1, 2), axis=1)
    k = len(pairs)
    return Net(net.n_parts, np.concatenate([net.pairs, pairs]),
               np.concatenate([net.kind, np.full(k, KIND.index("fastened"), np.uint8)]),
               np.concatenate([net.count, np.ones(k, np.uint16)]),
               np.concatenate([net.position, np.asarray(position, np.float32).reshape(-1, 3)]),
               np.concatenate([net.way, np.zeros((k, 3), np.float32)]), net.reason)


def save(net, path):
    with open(path, "wb") as handle:
        np.savez_compressed(handle, n_parts=net.n_parts, pairs=net.pairs, kind=net.kind, count=net.count,
                            position=net.position, way=net.way, reason=net.reason, kinds=json.dumps(KIND))


def load(path):
    with np.load(path) as data:
        return Net(int(data["n_parts"]),
                   *(data[name] for name in ("pairs", "kind", "count", "position", "way", "reason")))
