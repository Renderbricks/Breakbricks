"""Take the weaknesses of a simulation out of its poses.

What is one chunk to the end of the run is one rigid body and is repaired as one: its parts never move against each
other (rigid_groups). Parts that only tremble sit exactly on their rest pose. A part that has come to rest, or trembles
without getting anywhere, is held on the pose the simulation ended with; what still rolls slowly in the last frames
comes to rest there. The slide just before the rest can be shortened - in time, not in distance: every part still
arrives where the simulation left it, because a pile is only stable in the poses that were simulated together
(measured 14.12.2026: shortening the distance left up to half of the parts floating, _CLAUDE_/runs/261214_s04_repair).

The raw poses are never changed, so every setting can be tried again without simulating. Start reading at repair()."""
from dataclasses import dataclass

import numpy as np

from . import flicker
from . import poses as P

EASE_MM = 0.5                   # fastest correction per frame while a part settles onto the pose it is held on
TREMBLE_MM, TREMBLE_STEPS = 2.5, 12     # so long within so little of one pose: the part trembles, it does not move
END_STEPS = 24                  # a part still rolling slowly at the end gets this many frames to come to rest
RIGID_MM = 0.01                 # parts of one chunk never move farther against each other: what does is no body


@dataclass(frozen=True)
class RepairSettings:
    still_mm: float = 0.2       # never farther from the rest pose than this: the part did not really move
    rest_mm: float = 0.2        # travel per frame below this counts as calm
    rest_frames: int = 6        # for at least this many frames in a row: the part rests
    slide_mm: float = 2.0       # travel per frame below this, directly before the final rest, is after-slide
    slide: float = 0.5          # 0..1: share of the after-slide time that is kept
    smooth: bool = True         # take out flicker first (flicker.py)


def _calm_runs(calm, least):
    """[(first, last)] pose indices of the runs of calm steps that are at least `least` steps long"""
    edge = np.flatnonzero(np.diff(np.r_[False, calm, False].astype(np.int8)))
    return [(int(a), int(b)) for a, b in zip(edge[::2], edge[1::2], strict=True) if b - a >= least]


def calm_steps(poses, radius, s):
    """(frames - 1, n): steps in which a part does not really move: it is slow, or it trembles on the spot"""
    calm = P.travel(poses, radius) < s.rest_mm
    frames, half = len(poses), TREMBLE_STEPS // 2
    if frames <= TREMBLE_STEPS:
        return calm
    who = np.flatnonzero(~calm.all(0))
    middle = poses[half:frames - half, who]
    near = np.ones(middle.shape[:2], bool)                  # window around each middle pose
    for k in range(-half, half + 1):
        if k:
            other = poses[half + k:frames - half + k, who]
            near &= (np.linalg.norm(other[..., :3] - middle[..., :3], axis=-1)
                     + P.angle(other[..., 3:], middle[..., 3:]) * radius[who]) <= TREMBLE_MM
    tremble = np.zeros((frames - 1, len(who)), bool)
    for k in range(TREMBLE_STEPS):
        tremble[k:k + len(near)] |= near
    calm[:, who] |= tremble
    return calm


def rest_frame(poses, radius, s):
    """(n,) index of the first frame of the final rest; the number of frames where a part never rests"""
    frames = len(poses)
    moving = ~calm_steps(poses, radius, s)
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
    if first == 0:              # standing since the start: nothing may happen before the simulation moves it
        stir = np.flatnonzero((raw[1:last + 1] != raw[:last]).any(1))
        first = int(stir[0]) if len(stir) else last
        track[:first + 1] = raw[0]
    steps = min(max(1, int(np.ceil(1.5 * _distance(raw[first], end, radius) / EASE_MM))), last - first)
    if steps:
        track[first + 1:first + steps + 1] = _ease(raw[first], end, steps)
    track[first + steps:last + 1] = end


def _hurry(track, raw, v, first, last, radius, s):
    """The slide before the final rest (first..last), run through in a shorter time along the same path"""
    fast = np.flatnonzero(v[:first] >= s.slide_mm)
    stir = np.flatnonzero(v > 0)
    a = int(fast[-1]) + 1 if len(fast) else int(stir[0]) if len(stir) else 0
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


def _stop(track, raw, v, radius, s):
    """Rolls slowly until the last frame: the same path, ending rest_frames earlier and without a jump in speed"""
    last = len(track) - 1
    a = last - END_STEPS
    steps = END_STEPS - s.rest_frames
    if a < 0 or steps < 2 or v[a:].mean() >= s.slide_mm:
        return                  # fast parts are cut off by the end of the simulation, not at rest
    mark = np.r_[0.0, np.cumsum(v[a:])]
    u = np.arange(1, steps + 1) / steps
    entry = min(v[a] * steps, 3 * mark[-1])
    at = entry * (u ** 3 - 2 * u ** 2 + u) + mark[-1] * (3 * u ** 2 - 2 * u ** 3)
    k = np.clip(np.searchsorted(mark, at, side="right") - 1, 0, len(mark) - 2)
    t = np.clip((at - mark[k]) / np.maximum(mark[k + 1] - mark[k], 1e-12), 0, 1)
    track[a + 1:a + steps + 1] = P.blend(raw[a + k], raw[a + k + 1], t)
    track[a + steps:] = raw[last]


def rigid_groups(poses, radius, record):
    """(n,) the part that leads every part: the widest of those in its chunk in the last frame. Chunks only split, so
    these were one body all along, and the repair moves them as one. A part led by hand, one that stands at the end, and
    a chunk whose parts did move against each other (RIGID_MM) lead themselves: they are repaired part by part"""
    lead = np.arange(poses.shape[1])
    label = np.where(record.dynamic[-1] & ~record.fixed, record.labels[-1], -1 - lead)
    order = np.argsort(label, kind="stable")
    for parts in np.split(order, np.flatnonzero(np.diff(label[order])) + 1):
        if len(parts) < 2:
            continue
        ref = parts[np.argmax(radius[parts])]
        first = poses[:, ref, None].astype(float)
        for at in range(0, len(parts), flicker.BLOCK):
            some = parts[at:at + flicker.BLOCK]
            rel = P.relative(first, poses[:, some].astype(float))
            turn = P.angle(rel[..., 3:], rel[0, :, 3:]) * radius[some]
            if (np.linalg.norm(rel[..., :3] - rel[0, :, :3], axis=-1) + turn).max() > RIGID_MM:
                break
        else:
            lead[parts] = ref
    return lead


def _carry(out, poses, ref, parts):
    """The other parts of a group follow the track of the part that leads them (out[:, ref]), as they stand to it in the
    last frame. Where it stands as in the first or the last frame, so do they, bit for bit"""
    track = out[:, ref].astype(float)
    track[:, 3:] = P.unit(track[:, 3:])
    home = poses[-1, ref].astype(float)
    home[3:] = P.unit(home[3:])
    for at in range(0, len(parts), flicker.BLOCK):
        some = parts[at:at + flicker.BLOCK]
        rel = P.relative(home, poses[-1, some].astype(float))
        moved = P.compose(track[:, None], rel[None]).astype(out.dtype)
        for frame in (0, -1):
            moved[(out[:, ref] == poses[frame, ref]).all(1)] = poses[frame, some]
        out[:, some] = moved


def repair(poses, rest, radius, s, record=None):
    """A new array (frames, n, 7). rest: (n, 7) the poses of the unbroken model, radius: (n,) mm, record:
    flicker.Record; without it flicker stays and every part is repaired alone"""
    smooth = s.smooth and record is not None
    lead = np.arange(poses.shape[1]) if record is None else rigid_groups(poses, radius, record)
    if smooth:
        poses = flicker.smooth(poses, record, groups=lead)
    out = poses.copy()
    last = len(poses) - 1
    off = np.linalg.norm(poses[..., :3] - rest[..., :3], axis=-1) + P.angle(poses[..., 3:], rest[..., 3:]) * radius
    still = off.max(0) < s.still_mm
    v = P.travel(poses, radius)
    calm = calm_steps(poses, radius, s)
    wide = radius.copy()
    order = np.argsort(lead, kind="stable")
    groups = [g for g in np.split(order, np.flatnonzero(np.diff(lead[order])) + 1) if len(g) > 1]
    for parts in groups:                # a group is one body: as still, as calm and as fast as its parts together
        ref = lead[parts[0]]
        still[parts] = still[parts].all()
        v[:, ref], calm[:, ref] = v[:, parts].max(1), calm[:, parts].all(1)
        wide[ref] = (np.linalg.norm(poses[-1, parts, :3] - poses[-1, ref, :3], axis=1) + radius[parts]).max()
    out[:, still] = rest[still]
    for i in np.flatnonzero(~still & (lead == np.arange(len(lead)))):
        track, raw = out[:, i], poses[:, i]
        runs = _calm_runs(calm[:, i], s.rest_frames)
        for a, b in runs:
            _hold(track, raw, a, b, wide[i])
        if s.slide < 1 and runs and runs[-1][1] == last and runs[-1][0] > 0:
            _hurry(track, raw, v[:, i], *runs[-1], wide[i], s)
        elif not runs or runs[-1][1] != last:
            _stop(track, raw, v[:, i], wide[i], s)
    for parts in groups:
        ref = lead[parts[0]]
        if not still[ref]:
            _carry(out, poses, ref, parts[parts != ref])
    if smooth:                  # settling onto the pose of a rest can turn a part back twice, too
        out = flicker.smooth(out, record, groups=lead)
    return out
