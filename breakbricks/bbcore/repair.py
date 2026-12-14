"""Take the weaknesses of a simulation out of its poses.

Parts that only tremble sit exactly on their rest pose. A part that has come to rest is held on the pose the
simulation ended with. The slide just before the rest can be shortened - in time, not in distance: every part still
arrives where the simulation left it, because a pile is only stable in the poses that were simulated together
(measured 14.12.2026: shortening the distance left up to half of the parts floating, _CLAUDE_/runs/261214_s04_repair).

The raw poses are never changed, so every setting can be tried again without simulating. Start reading at repair()."""
from dataclasses import dataclass

import numpy as np

from . import poses as P

EASE_MM = 0.5                   # fastest correction per frame while a part settles onto the pose it is held on


@dataclass(frozen=True)
class RepairSettings:
    still_mm: float = 0.2       # never farther from the rest pose than this: the part did not really move
    rest_mm: float = 0.2        # travel per frame below this counts as calm
    rest_frames: int = 6        # for at least this many frames in a row: the part rests
    slide_mm: float = 2.0       # travel per frame below this, directly before the final rest, is after-slide
    slide: float = 0.5          # 0..1: share of the after-slide time that is kept


def _calm_runs(calm, least):
    """[(first, last)] pose indices of the runs of calm steps that are at least `least` steps long"""
    edge = np.flatnonzero(np.diff(np.r_[False, calm, False].astype(np.int8)))
    return [(int(a), int(b)) for a, b in zip(edge[::2], edge[1::2], strict=True) if b - a >= least]


def rest_frame(poses, radius, s):
    """(n,) index of the first frame of the final rest; the number of frames where a part never rests"""
    frames = len(poses)
    moving = P.travel(poses, radius) >= s.rest_mm
    start = np.where(moving.any(0), frames - 1 - np.argmax(moving[::-1], axis=0), 0)
    return np.where(frames - 1 - start >= s.rest_frames, start, frames)


def _distance(a, b, radius):
    return float(np.linalg.norm(a[:3] - b[:3]) + P.angle(a[3:], b[3:]) * radius)


def _ease(a, b, steps):
    """steps poses from a (excluded) to b (included, exactly), starting and ending without a jump in speed"""
    u = np.arange(1, steps + 1) / steps
    out = P.blend(a[None], b[None], u * u * (3 - 2 * u))
    out[-1] = b
    return out


def _hold(track, raw, first, last, radius):
    """Between the poses first and last a part is calm: settle quickly onto one pose and stay there"""
    end = raw[last]
    if first == 0:              # standing since the start: hold the start, go over to the end just before it moves
        steps = min(max(1, int(np.ceil(1.5 * _distance(raw[0], end, radius) / EASE_MM))), last)
        track[:last - steps + 1] = raw[0]
        track[last - steps + 1:last + 1] = _ease(raw[0], end, steps)
    else:
        steps = min(max(1, int(np.ceil(1.5 * _distance(raw[first], end, radius) / EASE_MM))), last - first)
        track[first + 1:first + steps + 1] = _ease(raw[first], end, steps)
        track[first + steps:last + 1] = end


def _hurry(track, raw, v, first, last, radius, s):
    """The slide before the final rest (first..last), run through in a shorter time along the same path"""
    fast = np.flatnonzero(v[:first] >= s.slide_mm)
    a = int(fast[-1]) + 1 if len(fast) else 0
    if first - a < 2:
        return
    way = np.r_[raw[a:first + 1], raw[last:last + 1]]       # the slide, then the creep of the calm as one last leg
    mark = np.r_[0.0, np.cumsum(v[a:first]), 0.0]
    mark[-1] = mark[-2] + _distance(raw[first], raw[last], radius)
    length = mark[-1]
    full = int(np.flatnonzero(P.travel(track[:, None], np.array([radius]))[:, 0]).max()) + 1 - a
    steps = min(full, max(int(np.ceil(1.5 * length / s.slide_mm)), int(round(s.slide * full)), 1))
    if steps >= full or length <= 0:
        return
    u = np.arange(1, steps + 1) / steps
    entry = min(v[a], 3 * length / steps) * steps           # start with the raw speed, never overshoot
    at = entry * (u ** 3 - 2 * u ** 2 + u) + length * (3 * u ** 2 - 2 * u ** 3)
    k = np.clip(np.searchsorted(mark, at, side="right") - 1, 0, len(mark) - 2)
    t = np.clip((at - mark[k]) / np.maximum(mark[k + 1] - mark[k], 1e-12), 0, 1)
    track[a + 1:a + steps + 1] = P.blend(way[k], way[k + 1], t)
    track[a + steps:] = raw[last]


def repair(poses, rest, radius, s):
    """A new array (frames, n, 7). rest: (n, 7) the poses of the unbroken model, radius: (n,) mm"""
    out = poses.copy()
    last = len(poses) - 1
    off = np.linalg.norm(poses[..., :3] - rest[..., :3], axis=-1) + P.angle(poses[..., 3:], rest[..., 3:]) * radius
    still = off.max(0) < s.still_mm
    out[:, still] = rest[still]
    v = P.travel(poses, radius)
    calm = v < s.rest_mm
    for i in np.flatnonzero(~still):
        track, raw = out[:, i], poses[:, i]
        runs = _calm_runs(calm[:, i], s.rest_frames)
        for a, b in runs:
            _hold(track, raw, a, b, radius[i])
        if s.slide < 1 and runs and runs[-1][1] == last and runs[-1][0] > 0:
            _hurry(track, raw, v[:, i], *runs[-1], radius[i], s)
    return out
