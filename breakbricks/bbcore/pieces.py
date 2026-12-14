"""A part's body as few convex pieces that follow its visible form, in the part's own frame, millimetres.

One hull per part fills every angle and recess, and whatever stands there is pushed out. pieces_of() therefore lets the
engine take the mesh apart and joins the pieces again as long as that fills no empty space one can see; the hollow
underside of a brick counts as full. Measured in _CLAUDE_/runs/261214_s09_penetration."""
import numpy as np

from .shapes import clip, shrink

VOXEL = 0.8                 # mm, edge of the cells that tell full from empty
COARSE = 0.15               # mm a round form may stick out of its piece: round pieces with many corners rock for ever
SPARE = 0.03                # share of the hull's volume that may be empty: then the hull is the piece
SMALL = 1.5                 # mm3: smaller pieces are dropped
_SCALE = 0.01               # the engine's decomposition has its tolerances at lengths around 1


def filled(vertices, triangles, voxel=VOXEL, closed=4):
    """(centres (v, 3), full (v,) bool, volume of a cell). Full: the surface passes through, or the surface closes the
    cell off in at least this many of the six axis directions"""
    low, size = vertices.min(0), np.maximum(np.ptp(vertices, axis=0), 1e-6)
    cells = np.maximum(np.ceil(size / voxel).astype(int), 1)
    edge = size / cells
    surface = np.zeros(cells, bool)
    corner = vertices[triangles]
    longest = np.linalg.norm(corner - np.roll(corner, 1, 1), axis=2).max(1, initial=0)
    steps = np.maximum(np.ceil(longest / (voxel * 0.6)).astype(int), 1)
    for m in np.unique(steps).tolist():
        points = (_grid(m) @ corner[steps == m]).reshape(-1, 3)
        surface[tuple(np.clip(((points - low) / edge).astype(int), 0, cells - 1).T)] = True
    sides = np.zeros(cells, int)
    for axis in range(3):
        sides += np.maximum.accumulate(surface, axis=axis)
        sides += np.flip(np.maximum.accumulate(np.flip(surface, axis), axis=axis), axis)
    centres = low + (np.stack(np.meshgrid(*map(np.arange, cells), indexing="ij"), -1) + 0.5) * edge
    return centres.reshape(-1, 3), (surface | (sides >= closed)).reshape(-1), float(edge.prod())


def _grid(m):
    """Weights (k, 3) of the points that cut each side of a triangle into m"""
    a, b = np.meshgrid(np.arange(m + 1), np.arange(m + 1), indexing="ij")
    keep = a + b <= m
    return np.stack([a[keep], b[keep], m - a[keep] - b[keep]], 1) / m


def _inside(planes, points, by):
    return (points @ planes[:, :3].T + planes[:, 3] <= -by).all(1)


def decompose(body, vertices, triangles, engine, spare=SPARE):
    """[(k, 3) corners] of convex pieces. body: the vertices without studs; vertices, triangles: the whole mesh"""
    whole, planes = engine.hull(body)
    if not len(triangles):
        return [whole]
    centres, full, cell = filled(vertices, triangles)
    empty = centres[~full]
    empty = empty[_inside(planes, empty, 0.35)]
    volume = engine.volume(whole)
    if len(empty) * cell < spare * volume:
        return [whole]
    parts = []
    for part in engine.decomposition(vertices, triangles):
        for plane in planes:                            # what reaches out of the body is a stud
            part = clip(part, plane[:3], -plane[3] + 1e-3)
            if part is None:
                break
        else:
            try:
                parts.append(engine.hull(part)[0])
            except ValueError:
                continue                                # nothing but a face is left of it
    parts = _join(parts, empty, max(spare / 2 * volume, 4.0) / cell, engine)
    return [p for p in parts if engine.volume(p) > SMALL] or parts[:1] or [whole]


def _join(parts, empty, most, engine):
    """Join pieces, the pair first that fills the fewest empty cells (the smaller one of equals), up to most cells"""
    parts = dict(enumerate(parts))
    known = {}                                          # (i, j) -> (cells, volume, corners); i < j never change

    def joint(i, j):
        try:
            corners, planes = engine.hull(np.concatenate([parts[i], parts[j]]))
        except ValueError:                              # the engine cannot: they stay apart
            return len(empty) + most + 1, 0.0, None
        return int(_inside(planes, empty, 0.25).sum()), engine.volume(corners), corners
    new = len(parts)
    while len(parts) > 1:
        names = list(parts)
        for a, i in enumerate(names):
            for j in names[a + 1:]:
                if (i, j) not in known:
                    known[i, j] = joint(i, j)
        i, j = min(known, key=lambda pair: (known[pair][0], known[pair][1], pair))
        if known[i, j][0] > most:
            break
        corners = known[i, j][2]
        parts = {name: p for name, p in parts.items() if name not in (i, j)} | {new: corners}
        known = {pair: value for pair, value in known.items() if i not in pair and j not in pair}
        new += 1
    return list(parts.values())


def coarse(points, engine, tol=COARSE):
    """Corners of a simpler hull, taken from the hull of points; nothing sticks out of it by more than tol"""
    points = engine.hull(points)[0]
    if len(points) <= 16:
        return points
    low, high = points.min(0), points.max(0)
    place = (points - (low + high) / 2) / np.maximum(high - low, 1e-6)
    signs = np.array([[x, y, z] for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)])
    use = sorted({*(place @ signs.T).argmax(0).tolist(), *points.argmin(0).tolist(), *points.argmax(0).tolist()})
    while True:
        corners, planes = engine.hull(points[use])
        out = (points @ planes[:, :3].T + planes[:, 3]).max(1)
        farthest = int(out.argmax())
        if out[farthest] <= tol or farthest in use:
            return corners
        use.append(farthest)


def pieces_of(body, vertices, triangles, engine):
    """[(k, 3) float32]: the pieces as the simulation uses them, a gap smaller than the part"""
    return [coarse(shrink(piece), engine).astype(np.float32) for piece in decompose(body, vertices, triangles, engine)]


def surface_samples(pieces, engine, step=2.0):
    """(q, 3) points on the surface of the pieces, about step mm from each other: a grid on every triangle, then one
    point per cell of half that size, because long thin triangles get many"""
    out = [np.empty((0, 3))]
    for piece in pieces:
        corner = engine.hull_triangles(piece)
        longest = np.linalg.norm(corner - np.roll(corner, 1, 1), axis=2).max(1)
        for triangle, m in zip(corner, np.maximum(np.ceil(longest / step).astype(int), 1).tolist(), strict=True):
            out.append(_grid(m) @ triangle)
    points = np.concatenate(out)
    cells = np.round(points / (step / 2)).astype(np.int64)
    return points[np.sort(np.unique(cells, axis=0, return_index=True)[1])]
