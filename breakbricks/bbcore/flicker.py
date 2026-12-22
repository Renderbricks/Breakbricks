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


def trembles(poses, corners):
    """(frames - 3, n) mm, as flicker(), of parts that move like this. A corner of a part that turns by more than a
    right angle per frame turns back all the time: there only its middle counts"""
    paths = corner_paths(poses, corners)
    spins = P.angle(poses[1:, :, 3:], poses[:-1, :, 3:]) > np.pi / 2
    spins = spins[:-2] | spins[1:-1] | spins[2:]
    return np.where(spins, flicker(paths.mean(2, keepdims=True)), flicker(paths))


def _average(a, b, c, chunk):
    """(k, 7) the poses b of k parts, every chunk moved as one body to the mean of twice where it is and where it was
    (a) and will be (c): its parts keep their places in it. chunk: (k,) 0, 1, .."""
    count = np.bincount(chunk)[:, None]

    def mean(x):
        return np.stack([np.bincount(chunk, x[:, j]) for j in range(x.shape[1])], 1) / count

    def turned(x):
        """How the chunks stand there, seen from b"""
        q = P.multiply(x[:, 3:], P.conjugate(b[:, 3:]))
        return P.unit(mean(np.where(q[:, :1] < 0, -q, q)))
    middle = mean(b[:, :3])
    to = (mean(a[:, :3]) + 2 * middle + mean(c[:, :3])) / 4
    turn = P.unit(turned(a) + turned(c) + [2, 0, 0, 0])[chunk]
    out = np.concatenate([to[chunk] + P.rotate(turn, b[:, :3] - middle[chunk]), P.multiply(turn, b[:, 3:])], 1)
    return np.where(((a == b) & (b == c)).all(1, keepdims=True), b, out)        # what rests stays, bit for bit


def smooth(poses, record, rounds=ROUNDS, least=SMOOTH_MM, groups=None):
    """A new array: where a part flickers its whole chunk is averaged over three frames, again and again until it is
    calm. What flickers even then shakes against its chunk, as the repair may leave it, and is averaged alone, or with
    the parts that carry its number in groups (n,): repair.rigid_groups. All else, the first and the last frame stay
    bit for bit."""
    out = poses.copy()
    frames, n = poses.shape[:2]
    if frames < 4:
        return out
    free = record.dynamic & ~record.fixed
    free[[0, -1]] = False
    look = np.flatnonzero(free.any(0))
    alone = (np.arange(n) if groups is None else np.asarray(groups))[None]
    for turn in range(2 * rounds):
        together = record.labels if turn < rounds else alone
        key = together.astype(np.int64) + (n + 1) * np.arange(frames)[:, None]       # one number per frame and chunk
        if turn == rounds:
            look = np.flatnonzero(free.any(0))
        found = []
        for at in range(0, len(look), BLOCK):
            some = look[at:at + BLOCK]
            row, k = np.nonzero(trembles(out[:, some].astype(float), record.corners[some]) > least)
            found += [key[row + 1, some[k]], key[row + 2, some[k]]]
        mark = np.isin(key, np.concatenate(found)) & free if found else np.zeros_like(free)
        look = np.flatnonzero(mark.any(0))
        if not len(look):
            break
        row, part = np.nonzero(mark)
        chunk = np.unique(key[row, part], return_inverse=True)[1].reshape(-1)
        out[row, part] = _average(*(out[row + k, part].astype(float) for k in (-1, 0, 1)), chunk)
    return out
