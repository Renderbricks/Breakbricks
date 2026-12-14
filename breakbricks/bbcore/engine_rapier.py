"""Rapier behind the engine interface (engine.py), and two geometry questions it answers fast."""
import numpy as np
import rapier3d as R

_SCALE = 0.01               # geometry questions: mm -> engine units of 10 cm, where its tolerances are at home


def hull(points):
    """Convex hull: its corner points and its planes (k, 4) with x . n + d <= 0 inside"""
    points = np.asarray(points, float)
    middle = points.mean(0)
    corners, faces = R.SharedShape.convex_hull((points - middle) * _SCALE).as_convex_polyhedron().to_trimesh()
    corners, faces = np.asarray(corners, float) / _SCALE + middle, np.asarray(faces, np.int64)
    a, b, c = (corners[faces[:, k]] for k in range(3))
    normal = np.cross(b - a, c - a)
    size = np.linalg.norm(normal, axis=1)
    normal, a = normal[size > 1e-9] / size[size > 1e-9][:, None], a[size > 1e-9]
    normal *= np.where(((a - corners.mean(0)) * normal).sum(1) < 0, -1, 1)[:, None]
    return corners, np.concatenate([normal, -(a * normal).sum(1)[:, None]], 1)


def volume(points):
    """Volume of the convex hull, mm3"""
    middle = np.asarray(points, float).mean(0)
    return R.Collider.convex_hull((np.asarray(points, float) - middle) * _SCALE).build().volume / _SCALE ** 3


def contacts(hulls, reach):
    """Pairs of hulls at most reach mm apart: (pairs (k, 2), depth of the overlap (k,), normal from the first to the
    second (k, 3))"""
    world = R.PhysicsWorld(gravity=(0, 0, 0))
    world.integration_parameters.length_unit = 0.3
    for i, points in enumerate(hulls):
        middle = points.mean(0)
        world.add_body(R.RigidBody.dynamic().translation(tuple(middle * _SCALE)),
                       [R.Collider.convex_hull((points - middle) * _SCALE).user_data(i)])
    world.detect_collisions()
    pairs, depth, normal = [], [], []
    for pair in world.narrow_phase.contact_pairs():
        best = None
        for manifold in pair.manifolds:
            for point in manifold.points:
                if best is None or point.dist < best[0]:
                    best = point.dist, manifold.data.normal
        if best is None or best[0] / _SCALE > reach:
            continue
        i, j = world.colliders[pair.collider1].user_data, world.colliders[pair.collider2].user_data
        n = np.array([best[1].x, best[1].y, best[1].z])
        pairs.append((i, j) if i < j else (j, i))
        normal.append(n if i < j else -n)
        depth.append(-best[0] / _SCALE)
    if not pairs:
        return np.empty((0, 2), np.int64), np.empty(0), np.empty((0, 3))
    order = np.lexsort(np.array(pairs).T[::-1])
    return np.array(pairs, np.int64)[order], np.array(depth)[order], np.array(normal)[order]
