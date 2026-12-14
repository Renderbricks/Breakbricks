"""Collision shapes: one convex hull per part, in millimetres.

A part's body without its studs (they sit inside the part above), a little smaller than the part. Concave parts overlap
their neighbours as hulls; such a pair would be pushed apart the moment its connection opens. separate() therefore cuts
both at the plane between them, where the cut costs the least, so nothing overlaps in the rest pose (measured on the
Galaxy Explorer, _CLAUDE_/runs/261214_s02_real_model: released without gravity nothing moves; uncut, all parts flew
off)."""
import numpy as np

GAP = 0.05                  # mm, every side: the value that let walls stand and break cleanly (261213_bullet_jitter)
STUD_RADIUS, STUD_HEIGHT = 2.6, 2.1     # mm, a little more than a stud (2.4 and 1.8)


def strip_studs(vertices, studs):
    """Vertices without studs. studs: [(foot, direction)] in the same frame"""
    keep = np.ones(len(vertices), bool)
    for foot, up in studs:
        away = vertices - np.asarray(foot, float)
        height = away @ np.asarray(up, float)
        radius = np.linalg.norm(away - height[:, None] * np.asarray(up, float), axis=1)
        keep &= ~((radius < STUD_RADIUS) & (height > 0.05) & (height < STUD_HEIGHT))
    body = vertices[keep]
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


def separate(hulls, contacts, hull, gap=0.02, rounds=4, progress=None):
    """Cut overlapping neighbours apart. contacts(hulls, reach) -> (pairs, depth, normal); hull(points) -> (points,
    planes). Returns the new list, the cuts [(i, j, depth)] and how many pairs still overlap"""
    out, cuts, planes = list(hulls), [], {}

    def normals(i):
        if i not in planes:
            planes[i] = np.unique(np.round(hull(out[i])[1][:, :3], 3), axis=0)
        return planes[i]

    left = 0
    for turn in range(rounds):
        pairs, depth, normal = contacts(out, 0.0)
        bad = np.flatnonzero(depth > gap)
        left = len(bad)
        if not left:
            break
        for count, k in enumerate(bad[np.argsort(-depth[bad], kind="stable")]):
            if progress and count % 50 == 0 and progress((turn + count / left) / rounds) is False:
                return out, cuts, left
            i, j = pairs[k].tolist()
            directions = np.concatenate([normal[k][None], normals(i), -normals(j)])
            a, b = out[i] @ directions.T, out[j] @ directions.T
            over = a.max(0) - b.min(0)
            if over.min() <= 0:
                continue                            # an earlier cut already parted them
            best = int(np.argmin(over / np.minimum(np.ptp(a, axis=0), np.ptp(b, axis=0))))
            n = directions[best] / np.linalg.norm(directions[best])
            middle = ((out[i] @ n).max() + (out[j] @ n).min()) / 2
            for part, new in ((i, clip(out[i], n, middle - gap / 2)), (j, clip(out[j], -n, -middle - gap / 2))):
                if new is not None and new is not out[part]:
                    out[part] = new
                    planes.pop(part, None)
            cuts.append((i, j, float(over[best])))
    else:
        left = int((contacts(out, 0.0)[1] > gap).sum())
    return out, cuts, left


def touch_score(vertices, planes, pairs, reach):
    """How much the parts of each pair really touch: the share of one part's vertices inside the other's hull (reach
    mm more), both ways added. Boxes that merely cross give 0."""
    score = np.zeros(len(pairs))
    for k, (i, j) in enumerate(np.asarray(pairs).tolist()):
        for a, b in ((i, j), (j, i)):
            p = planes[b]
            score[k] += (vertices[a] @ p[:, :3].T + p[:, 3] <= reach).all(1).mean()
    return score
