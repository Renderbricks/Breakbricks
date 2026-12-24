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


def nearest(points, corners, limit, leaf=32):
    """How far the nearest of the points is from a surface of triangles, mm; inf where that is more than limit. Every
    distance found narrows what is still looked at"""
    if not len(points) or not len(corners):
        return np.inf
    low, high = corners.min(1), corners.max(1)
    points = points[_apart(points, points, low.min(0), high.max(0)) <= limit]
    if not len(points):
        return np.inf
    close = _apart(points.min(0), points.max(0), low, high) <= limit
    if not close.any():
        return np.inf
    corners, low, high = corners[close], low[close], high[close]
    some = points[::len(points) // 200 + 1], corners[::len(corners) // 1000 + 1, 0]
    best = min(limit, np.sqrt(((some[0][:, None] - some[1]) ** 2).sum(-1).min()) + 1e-9)
    found, todo, leaves = np.inf, [points], []
    while todo:
        mine = todo.pop()
        if len(mine) <= leaf:
            leaves.append(mine)
        else:
            half = np.argsort(mine[:, int(np.argmax(np.ptp(mine, axis=0)))], kind="stable")
            todo += [mine[half[:len(mine) // 2]], mine[half[len(mine) // 2:]]]
    away = [_apart(mine.min(0), mine.max(0), low.min(0), high.max(0)) for mine in leaves]
    for k in np.argsort(away):
        if away[k] > best:
            break
        off = _apart(leaves[k].min(0), leaves[k].max(0), low, high)
        close = np.flatnonzero(off <= best)
        close = close[np.argsort(off[close])]
        for at in range(0, len(close), 256):
            if off[close[at]] > best:
                break
            found = min(found, float(_to_triangles(leaves[k], corners[close[at:at + 256]]).min()))
            best = min(best, found)
    return found if found <= limit else np.inf


def _apart(low, high, other_low, other_high):
    """Distance of boxes, 0 where they overlap"""
    return np.linalg.norm(np.maximum(0, np.maximum(other_low - high, low - other_high)), axis=-1)


def along_edges(vertices, corners, step=2.0):
    """The vertices and points every step mm on the longer edges: a bar across a beam touches it where it has no vertex"""
    ends = np.stack([corners, np.roll(corners, -1, 1)], 2).reshape(-1, 2, 3)
    long = ends[np.linalg.norm(ends[:, 1] - ends[:, 0], axis=1) > step]
    turned = np.lexsort(long.transpose(2, 0, 1), axis=1)[:, 0] == 1             # an edge belongs to two triangles: once is enough
    long[turned] = long[turned][:, ::-1]
    a, b = np.unique(long.reshape(-1, 6), axis=0).reshape(-1, 2, 3).transpose(1, 0, 2)
    count = np.ceil(np.linalg.norm(b - a, axis=1) / step).astype(int)
    out = [vertices]
    for n in np.unique(count[count > 1]).tolist():
        t = (np.arange(1, n) / n)[:, None, None]
        out.append((a[count == n] * (1 - t) + b[count == n] * t).reshape(-1, 3))
    return np.concatenate(out)


def score(one, other, reach):
    """How much two parts really touch, from what one sees: the share of one part's vertices at most reach mm off the
    surface of the other, both ways added. Parts that merely cross or stand inside each other give 0: a canopy does not
    touch what sits in the cockpit. A part is (vertices (k, 3), corners of its triangles (t, 3, 3), points along its
    edges)"""
    return sum((surface_distance(a[0], b[1], reach) <= reach).mean() for a, b in ((one, other), (other, one)))


def gap(one, other, limit):
    """How far the visible surfaces of two parts are apart, mm; inf beyond limit"""
    first = nearest(one[2], other[1], limit)
    return min(first, nearest(other[2], one[1], min(first, limit)))
