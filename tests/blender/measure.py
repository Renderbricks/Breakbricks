"""What one sees and does not want to see, measured on the objects of the scene: flicker, and parts in other parts."""
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree

from breakbricks.bbcore import flicker
from breakbricks.bl import pipeline

CELL = 0.8                  # mm: one sample point per cell of this size
WAYS = [Vector(v).normalized() for v in ((.31, .83, .46), (-.71, .12, .69), (.21, -.57, .79))]


def flicker_steps(worlds, parts, mm):
    """(frames - 3, n) mm, as flicker.flicker, at the corners of the objects' boxes. worlds: (frames, n, 4, 4)"""
    box = np.array([[list(corner) for corner in ob.bound_box] for ob in parts])
    out = np.empty((len(worlds) - 3, len(parts)))
    for i in range(len(parts)):
        m = worlds[:, i]
        out[:, i] = flicker.flicker((box[i] @ m[:, :3, :3].transpose(0, 2, 1) + m[:, None, :3, 3])[:, None] * mm)[:, 0]
    return out


class Solid:
    """The closed mesh of an object in its own frame, its scale in it, mm"""
    def __init__(self, ob, world, mm):
        mesh = ob.data
        mesh.calc_loop_triangles()
        v = np.array([p.co for p in mesh.vertices]) * np.linalg.norm(world[:3, :3], axis=0) * mm
        t = np.array([tri.vertices for tri in mesh.loop_triangles])
        self.tree = BVHTree.FromPolygons(v.tolist(), t.tolist())
        points = np.concatenate([v, v[t].mean(1), (v[t] + np.roll(v[t], 1, 1)).reshape(-1, 3) / 2])
        cells = np.round(points / CELL).astype(int)
        self.points = points[np.unique(cells, axis=0, return_index=True)[1]]
        self.low, self.high = v.min(0), v.max(0)

    def holds(self, point):
        votes = 0
        for way in WAYS:
            hits, at = 0, Vector(point)
            while hits < 60:
                place = self.tree.ray_cast(at, way)[0]
                if place is None:
                    break
                hits, at = hits + 1, place + way * 1e-3
            votes += hits % 2
        return votes >= 2


def _deepest(a, b, least):
    """The deepest sample point of a = (Solid, rotation, place) inside b, mm; 0 below least"""
    (solid, ra, ta), (other, rb, tb) = a, b
    p = (solid.points @ ra.T + ta - tb) @ rb
    p = p[((p > other.low + least) & (p < other.high - least)).all(1)]
    for depth, point in sorted(((other.tree.find_nearest(q)[3], q) for q in p.tolist()), reverse=True):
        if depth <= least:
            break
        if other.holds(point):
            return depth
    return 0.0


def stranger_overlaps(case, prepared, worlds, deeper=0.5):
    """[(part, part, mm)] of parts deeper in each other than that in the last of these worlds, though they neither hang
    together in the model nor sit in each other there"""
    mm, parts = prepared.mm, case.parts
    solids = [Solid(ob, worlds[0, i], mm) for i, ob in enumerate(parts)]
    turn = worlds[-1, :, :3, :3] / np.linalg.norm(worlds[-1, :, :3, :3], axis=1, keepdims=True)
    at = worlds[-1, :, :3, 3] * mm
    middle = np.array([(s.low + s.high) / 2 for s in solids])
    half = np.array([(s.high - s.low) / 2 for s in solids])
    centre = np.einsum("pij,pj->pi", turn, middle) + at
    reach = np.einsum("pij,pj->pi", np.abs(turn), half)
    known = np.concatenate([pipeline.used_net(prepared).pairs, prepared.shapes.nested])
    known = {tuple(pair) for pair in known.tolist()}
    out = []
    for i in range(len(parts)):
        for j in (np.flatnonzero((np.abs(centre - centre[i]) < reach + reach[i] - deeper).all(1))).tolist():
            if j <= i or (i, j) in known or _as_it_was(worlds, i, j, mm):
                continue
            a, b = (solids[i], turn[i], at[i]), (solids[j], turn[j], at[j])
            depth = max(_deepest(a, b, deeper), _deepest(b, a, deeper))
            if depth > deeper:
                out.append((i, j, round(depth, 2)))
    return out


def _as_it_was(worlds, i, j, mm):
    was, now = (np.linalg.solve(w[i], w[j]) for w in (worlds[0], worlds[-1]))
    size = np.linalg.norm(worlds[0, i, :3, 0]) * mm
    return np.abs(was[:3, :3] - now[:3, :3]).max() < 2e-3 and np.abs(was[:3, 3] - now[:3, 3]).max() * size < 0.05
