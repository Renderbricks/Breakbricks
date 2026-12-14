"""Find and take out flicker: a corner of a part that turns back twice running. Once can be a bounce or a corner of a
tumbling part; twice in three frames is what the eye sees as trembling."""
from dataclasses import dataclass

import numpy as np

from . import poses as P

FLICKER_MM = 0.15           # what counts as flicker when it is measured
SMOOTH_MM = 0.1             # from here on it is smoothed
ROUNDS = 10
BLOCK = 500                 # parts at a time: all corners of all frames of a large model are gigabytes


@dataclass(frozen=True)
class Record:
    """What the smoothing must know of a run"""
    labels: np.ndarray      # (frames, n) the chunk of every part on the way to each frame
    dynamic: np.ndarray     # (frames, n) whether it moves
    corners: np.ndarray     # (n, c, 3) corners of the parts' boxes, in the frame of their poses
    fixed: np.ndarray       # (n,) led by hand: never touched


def flicker(paths):
    """(frames - 3, n) mm: row j is the smallest of the steps from frame j to j + 3 where a corner turns back both at
    j + 1 and at j + 2, else 0; the largest over the corners. paths: (frames, n, c, 3)"""
    v = np.diff(paths, axis=0)
    length = np.linalg.norm(v, axis=-1)
    turn = (v[:-1] * v[1:]).sum(-1) < -0.2 * length[:-1] * length[1:]
    small = np.minimum(np.minimum(length[:-2], length[1:-1]), length[2:])
    return np.where(turn[:-1] & turn[1:], small, 0.0).max(-1, initial=0.0)


def corner_paths(poses, corners):
    """(frames, n, c, 3)"""
    return P.rotate(poses[:, :, None, 3:], corners[None]) + poses[:, :, None, :3]


def _average(poses):
    """Poses 1 .. -1, each the mean of twice itself and its neighbours"""
    a, b, c = poses[:-2], poses[1:-1], poses[2:]

    def along(q):
        return np.where((q * b[..., 3:]).sum(-1, keepdims=True) < 0, -q, q)
    out = np.concatenate([(a[..., :3] + 2 * b[..., :3] + c[..., :3]) / 4,
                          P.unit(along(a[..., 3:]) + 2 * b[..., 3:] + along(c[..., 3:]))], -1)
    return np.where(((a == b) & (b == c)).all(-1, keepdims=True), b, out)       # what rests stays, bit for bit


def smooth(poses, record, rounds=ROUNDS, least=SMOOTH_MM):
    """A new array: where a part flickers its whole chunk is averaged over three frames, again and again until it is
    calm. All else, the first and the last frame stay bit for bit."""
    out = poses.copy()
    frames, n = poses.shape[:2]
    if frames < 4:
        return out
    free = record.dynamic & ~record.fixed
    free[[0, -1]] = False
    key = record.labels.astype(np.int64) + (n + 1) * np.arange(frames)[:, None]      # one number per frame and chunk
    look = np.flatnonzero(free.any(0))
    for _ in range(rounds):
        found = []
        for at in range(0, len(look), BLOCK):
            some = look[at:at + BLOCK]
            row, k = np.nonzero(flicker(corner_paths(out[:, some].astype(float), record.corners[some])) > least)
            found += [key[row + 1, some[k]], key[row + 2, some[k]]]
        mark = np.isin(key, np.concatenate(found)) & free if found else np.zeros_like(free)
        look = np.flatnonzero(mark.any(0))
        if not len(look):
            break
        for at in range(0, len(look), BLOCK):
            some = look[at:at + BLOCK]
            old = out[:, some].astype(float)
            old[1:-1] = np.where(mark[1:-1, some, None], _average(old), old[1:-1])
            out[:, some] = np.where(mark[:, some, None], old, out[:, some])
    return out
