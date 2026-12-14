"""Take the weaknesses of a simulation out of its poses: parts that only tremble sit exactly on their rest pose,
parts that have come to rest stay there, and the slide just before the rest can be shortened. The raw poses stay
untouched, so every setting can be tried again without simulating."""
from dataclasses import dataclass

import numpy as np

from . import poses as P


@dataclass(frozen=True)
class RepairSettings:
    still_mm: float = 0.5       # farthest from the rest pose below this: the part never really left it
    rest_mm: float = 0.05       # travel per frame below this counts as resting
    rest_frames: int = 6        # for at least this many frames in a row, up to the last frame
    slide_mm: float = 2.0       # travel per frame below this, directly before the rest, is after-slide
    slide: float = 1.0          # 0..1: share of the after-slide path that is kept


def _last_run(calm):
    """First index of the unbroken run of True that ends at the last row, per column; the row count if there is none"""
    moving = ~calm
    n = len(calm)
    return np.where(moving.any(0), n - np.argmax(moving[::-1], axis=0), 0)


def rest_frame(poses, radius, s):
    """(n,) index of the first frame of the final rest; the number of frames where a part never rests"""
    frames = len(poses)
    start = _last_run(P.travel(poses, radius) < s.rest_mm)      # rest from pose `start` on
    return np.where(frames - 1 - start >= s.rest_frames, start, frames)


def _shorten(v, keep):
    """Travel per frame v of a slide, braked smoothly so that its sum is keep times the old one (if it can be)"""
    u = np.arange(len(v)) / len(v)
    brake = u * u * (3 - 2 * u)
    goal, low, high = keep * v.sum(), 0.0, 1.0
    while (v * np.maximum(0, 1 - high * brake)).sum() > goal and high < 1e6:
        high *= 2
    for _ in range(50):
        c = (low + high) / 2
        low, high = (c, high) if (v * np.maximum(0, 1 - c * brake)).sum() > goal else (low, c)
    return v * np.maximum(0, 1 - high * brake)


def repair(poses, rest, radius, s):
    """A new array (frames, n, 7). rest: (n, 7) the poses of the unbroken model"""
    out = poses.copy()
    frames = len(poses)
    off = np.linalg.norm(poses[..., :3] - rest[..., :3], axis=-1) + P.angle(poses[..., 3:], rest[..., 3:]) * radius
    still = off.max(0) < s.still_mm
    out[:, still] = rest[still]
    start = rest_frame(poses, radius, s)
    v = P.travel(poses, radius)
    for i in np.nonzero(~still & (start < frames))[0]:
        r = int(start[i])
        if s.slide < 1:
            a = r - int(np.argmax(np.r_[v[:r, i][::-1] >= s.slide_mm, True]))
            if r - a > 1:
                raw = np.r_[0.0, np.cumsum(v[a:r, i])]
                new = np.r_[0.0, np.cumsum(_shorten(v[a:r, i], s.slide))]
                k = np.clip(np.searchsorted(raw, new, side="right") - 1, 0, r - a - 1)
                t = np.clip((new - raw[k]) / np.maximum(raw[k + 1] - raw[k], 1e-12), 0, 1)
                out[a:r + 1, i] = P.blend(poses[a + k, i], poses[a + k + 1, i], t)
        out[r:, i] = out[r, i]
    return out
