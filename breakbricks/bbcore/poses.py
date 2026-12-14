"""Pose arrays (..., 7): x y z in mm, then the quaternion qw qx qy qz."""
import numpy as np


def unit(q):
    """Quaternions (or vectors) of length 1"""
    return q / np.linalg.norm(q, axis=-1, keepdims=True)


def rotate(q, v):
    """Vectors v turned by the quaternions q"""
    w, u = q[..., :1], q[..., 1:]
    return v + 2 * np.cross(u, np.cross(u, v) + w * v)


def multiply(a, b):
    """The turn b, then the turn a"""
    w, x, y, z = np.moveaxis(a, -1, 0)
    p, q, r, s = np.moveaxis(b, -1, 0)
    return np.stack([w * p - x * q - y * r - z * s, w * q + x * p + y * s - z * r,
                     w * r - x * s + y * p + z * q, w * s + x * r - y * q + z * p], -1)


def conjugate(q):
    return q * np.array([1, -1, -1, -1], q.dtype)


def angle(a, b):
    """Angle between the orientations a and b in radians, whatever the sign of the quaternions. Written with the
    length of the difference: arccos of the product would turn rounding into 0.02 degrees."""
    half = np.minimum(np.linalg.norm(a - b, axis=-1), np.linalg.norm(a + b, axis=-1)) / 2
    return 4 * np.arcsin(np.clip(half, 0, 1))


def rotation_vector(q):
    """Axis times angle of a quaternion"""
    q = np.where(q[..., :1] < 0, -q, q)
    s = np.linalg.norm(q[..., 1:], axis=-1, keepdims=True)
    return q[..., 1:] * np.where(s > 1e-12, 2 * np.arctan2(s, q[..., :1]) / np.maximum(s, 1e-12), 2.0)


def travel(poses, radius):
    """(n_frames - 1, n): how far each part moved from frame to frame in mm: its centre plus angle times radius"""
    step = np.linalg.norm(np.diff(poses[..., :3], axis=0), axis=-1)
    return step + angle(poses[1:, :, 3:], poses[:-1, :, 3:]) * radius


def blend(a, b, t):
    """Between two poses: position linear, rotation along the shorter arc"""
    t = np.asarray(t, dtype=float)[..., None]
    qa, qb = a[..., 3:], b[..., 3:]
    dot = (qa * qb).sum(-1, keepdims=True)
    qb, dot = np.where(dot < 0, -qb, qb), np.abs(dot)
    theta = np.arccos(np.clip(dot, -1, 1))
    s = np.sin(theta)
    flat = s < 1e-4
    safe = np.where(flat, 1.0, s)
    wa = np.where(flat, 1 - t, np.sin((1 - t) * theta) / safe)
    wb = np.where(flat, t, np.sin(t * theta) / safe)
    return np.concatenate([a[..., :3] * (1 - t) + b[..., :3] * t, unit(wa * qa + wb * qb)], -1)


def compose(parent, local):
    """The world pose of something with the pose local under parent"""
    return np.concatenate([parent[..., :3] + rotate(parent[..., 3:], local[..., :3]),
                           multiply(parent[..., 3:], local[..., 3:])], -1)


def relative(parent, world):
    """The pose of world seen from parent"""
    back = conjugate(parent[..., 3:])
    return np.concatenate([rotate(back, world[..., :3] - parent[..., :3]), multiply(back, world[..., 3:])], -1)


def matrices(poses):
    """(..., 4, 4)"""
    w, x, y, z = np.moveaxis(poses[..., 3:], -1, 0)
    m = np.zeros(poses.shape[:-1] + (4, 4), np.float64)
    m[..., 0, 0], m[..., 0, 1], m[..., 0, 2] = 1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)
    m[..., 1, 0], m[..., 1, 1], m[..., 1, 2] = 2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)
    m[..., 2, 0], m[..., 2, 1], m[..., 2, 2] = 2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)
    m[..., :3, 3] = poses[..., :3]
    m[..., 3, 3] = 1
    return m


def continuous(q):
    """Quaternions along axis 0 without sign flips between neighbours"""
    q = q.copy()
    if len(q) > 1:
        flip = np.cumprod(np.where((q[1:] * q[:-1]).sum(-1) < 0, -1, 1), axis=0)
        q[1:] *= flip[..., None]
    return q


def from_matrices(m):
    """Poses of rigid (..., 4, 4) matrices; the quaternion sign is continuous along axis 0"""
    r = m[..., :3, :3]
    xx, yy, zz = r[..., 0, 0], r[..., 1, 1], r[..., 2, 2]
    # four ways to the same quaternion, each scaled by one component: take the one with the largest
    k = np.stack([
        np.stack([1 + xx + yy + zz, r[..., 2, 1] - r[..., 1, 2], r[..., 0, 2] - r[..., 2, 0],
                  r[..., 1, 0] - r[..., 0, 1]], -1),
        np.stack([r[..., 2, 1] - r[..., 1, 2], 1 + xx - yy - zz, r[..., 0, 1] + r[..., 1, 0],
                  r[..., 0, 2] + r[..., 2, 0]], -1),
        np.stack([r[..., 0, 2] - r[..., 2, 0], r[..., 0, 1] + r[..., 1, 0], 1 - xx + yy - zz,
                  r[..., 1, 2] + r[..., 2, 1]], -1),
        np.stack([r[..., 1, 0] - r[..., 0, 1], r[..., 0, 2] + r[..., 2, 0], r[..., 1, 2] + r[..., 2, 1],
                  1 - xx - yy + zz], -1)], -2)
    best = np.argmax(np.diagonal(k, axis1=-2, axis2=-1), -1)
    q = unit(np.take_along_axis(k, best[..., None, None], -2)[..., 0, :])
    return np.concatenate([m[..., :3, 3], continuous(q) if q.ndim > 1 else q], -1)


def inherit(linvel, angvel, centre, child_centres):
    """(k, 3): the velocity of points of a turning body: what the pieces of a chunk take with them"""
    return linvel + np.cross(angvel, child_centres - centre)
