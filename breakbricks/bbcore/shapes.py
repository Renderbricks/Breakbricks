"""Questions about convex shapes, in millimetres: a part's body without its studs, drawing a shape together by the gap
that lets walls stand and break cleanly, cutting it at a plane, and how much two parts touch. How a part becomes the
pieces that collide is in pieces.py."""
import numpy as np

GAP = 0.05                  # mm, every side: the value that let walls stand and break cleanly (261213_bullet_jitter)
STUD_RADIUS, STUD_HEIGHT = 2.6, 2.1     # mm, a little more than a stud (2.4 and 1.8)


def stud_vertices(vertices, studs):
    """(k,) bool: which vertices belong to a stud. studs: [(foot, direction)] in the same frame. A baseplate has 500 studs
    and a million vertices: along its longest side only those near a stud are looked at"""
    on = np.zeros(len(vertices), bool)
    if not len(studs) or not len(vertices):
        return on
    side = int(np.argmax(np.ptp(vertices, axis=0)))
    order = np.argsort(vertices[:, side], kind="stable")
    line, reach = vertices[order, side], STUD_RADIUS + STUD_HEIGHT
    for foot, up in studs:
        foot, up = np.asarray(foot, float), np.asarray(up, float)
        a, b = np.searchsorted(line, [foot[side] - reach, foot[side] + reach])
        near = order[a:b]
        away = vertices[near] - foot
        height = away @ up
        radius = np.linalg.norm(away - height[:, None] * up, axis=1)
        on[near[(radius < STUD_RADIUS) & (height > 0.05) & (height < STUD_HEIGHT)]] = True
    return on


def strip_studs(vertices, studs):
    """Vertices without studs. studs: [(foot, direction)] in the same frame"""
    body = vertices[~stud_vertices(vertices, studs)]
    return body if len(body) >= 4 and np.ptp(body, axis=0).min() > 0.3 else vertices


def shrink(points, gap=GAP):
    """The points drawn together so that the bounding box loses gap on every side (at most 40 % of its size)"""
    low, high = points.min(0), points.max(0)
    size = np.maximum(high - low, 1e-6)
    return (low + high) / 2 + (points - (low + high) / 2) * np.maximum(0.2, (size - 2 * gap) / size)


def _outline(points):
    """Indices of the convex hull of 2D points (Andrew's monotone chain)"""
    order = np.lexsort((points[:, 1], points[:, 0])).tolist()
    xy = points.tolist()
    out = []
    for sequence in (order, order[::-1]):
        part = []
        for i in sequence:
            while len(part) > 1:
                (ax, ay), (bx, by), (cx, cy) = xy[part[-2]], xy[part[-1]], xy[i]
                if (bx - ax) * (cy - ay) - (by - ay) * (cx - ax) > 1e-9:
                    break
                part.pop()
            part.append(i)
        out += part[:-1]
    return out or order[:1]


def clip(points, normal, at, thin=0.15):
    """Points whose hull is hull(points) on the side x . normal <= at; None where less than thin mm would be left"""
    h = points @ normal - at
    inside = h <= 0
    if inside.all():
        return points
    if not inside.any() or -h.min() < thin:
        return None
    keep, drop = points[inside], points[~inside]
    a, b = h[inside][:, None, None], h[~inside][None, :, None]
    cut = (keep[:, None] + a / (a - b) * (drop[None] - keep[:, None])).reshape(-1, 3)
    u = np.cross(normal, np.eye(3)[np.argmin(np.abs(normal))])
    u /= np.linalg.norm(u)
    return np.concatenate([keep, cut[_outline(np.stack([cut @ u, cut @ np.cross(normal, u)], 1))]])


def surface_distance(points, corners, limit, block=64):
    """(k,) how far each point is from a surface of triangles (t, 3, 3), mm; inf where that is more than limit"""
    out = np.full(len(points), np.inf)
    if not len(points) or not len(corners):
        return out
    low, high = corners.min(1) - limit, corners.max(1) + limit
    near = np.flatnonzero(((points >= low.min(0)) & (points <= high.max(0))).all(1))
    if not len(near):
        return out
    near = near[np.argsort(points[near, int(np.argmax(np.ptp(points[near], axis=0)))], kind="stable")]
    for at in range(0, len(near), block):               # neighbours: few triangles are near all of them
        some = near[at:at + block]
        mine = points[some]
        close = ((low <= mine.max(0)) & (high >= mine.min(0))).all(1)
        if close.any():
            found = _to_triangles(mine, corners[close]).min(1)
            out[some] = np.where(found <= limit, found, np.inf)
    return out


def _to_triangles(points, corners):
    """(k, t) distance of every point to every triangle"""
    p, best = points[:, None], None
    normal = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])
    size = np.linalg.norm(normal, axis=1)
    flat = size > 1e-12
    normal = normal / np.where(flat, size, 1)[:, None]
    above = np.broadcast_to(flat, (len(points), len(corners))).copy()       # its foot lies in the triangle
    for a, b in ((0, 1), (1, 2), (2, 0)):
        edge, way = corners[:, b] - corners[:, a], p - corners[:, a]
        t = np.clip((way * edge).sum(-1) / np.maximum((edge * edge).sum(-1), 1e-24), 0, 1)
        off = ((way - t[..., None] * edge) ** 2).sum(-1)
        best = off if best is None else np.minimum(best, off)
        above &= (way * np.cross(normal, edge)).sum(-1) >= 0
    height = ((p - corners[:, 0]) * normal).sum(-1)
    return np.sqrt(np.where(above, height * height, best))


def touch(meshes, pairs, reach, limit):
    """(score (k,), gap (k,) mm) of pairs of parts, both from what one sees. score, how much they really touch: the share
    of one part's vertices at most reach mm off the surface of the other, both ways added; parts that merely cross or
    stand inside each other give 0: a canopy does not touch what sits in the cockpit. gap: how far the nearest vertex is
    from the other part, inf beyond limit. meshes: per part (vertices (k, 3), corners of its triangles (t, 3, 3))"""
    score, gap = np.zeros(len(pairs)), np.full(len(pairs), np.inf)
    for k, (i, j) in enumerate(np.asarray(pairs).tolist()):
        for a, b in ((i, j), (j, i)):
            off = surface_distance(meshes[a][0], meshes[b][1], max(limit, reach))
            score[k] += (off <= reach).mean()
            gap[k] = min(gap[k], off.min())
    return score, gap
