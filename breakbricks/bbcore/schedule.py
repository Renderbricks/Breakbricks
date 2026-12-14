"""When connections open. A control that only releases opens a connection where it touches it; one that pushes opens what
holds the fragment it runs into (fragments.py); a frame set by hand beats both."""
from dataclasses import dataclass

import numpy as np

from .constants import NEVER


@dataclass(frozen=True)
class Volume:
    shape: str              # "SPHERE": radius 1 in its own space, "BOX": half size 1
    world: np.ndarray       # (n_frames, 4, 4) own space -> sim space, its display size folded in
    delay: int = 0          # frames after the first touch
    spread: int = 0         # plus a random 0..spread frames per connection
    seed: int = 0
    push: bool = False      # it runs into parts; delay counts, spread does not


DEEP_MM = 1.0                # a part is hit once something is this far inside it: grazing breaks nothing
THIN = 0.5                   # ... or, inside a thin control, this share of its half size
EARLY = 1                    # frames: what is hit opens before it is pressed. More, and what hangs over falls too soon
TURN = np.radians(4)         # a volume that turns is looked at this often


def _local(world, position):
    """Positions (m, 3) as the volume sees them; None: it has no size"""
    if abs(np.linalg.det(world[:3, :3])) < 1e-12:
        return None
    return np.linalg.solve(world[:3, :3], (position - world[:3, 3]).T).T


def _touches(shape, a, b):
    """Which of the straight ways a -> b (m, 3), in the volume's own space, meet it"""
    way = b - a
    if shape == "SPHERE":
        length = (way * way).sum(1)
        t = np.clip(-(a * way).sum(1) / np.where(length > 0, length, 1), 0, 1)
        near = a + t[:, None] * way
        return (near * near).sum(1) <= 1
    with np.errstate(divide="ignore", invalid="ignore"):
        one, two = (-1 - a) / way, (1 - a) / way
    stands = way == 0                           # no motion along this axis: inside all the time, or never
    within = np.abs(a) <= 1
    enter = np.where(stands, np.where(within, 0, np.inf), np.minimum(one, two)).max(1)
    leave = np.where(stands, np.where(within, 1, -np.inf), np.maximum(one, two)).min(1)
    return np.maximum(enter, 0) <= np.minimum(leave, 1)


def _steps(a, b):
    """Into how many straight ways the motion between two frames is cut: one, and more where the volume turns"""
    rows = [m[:3, :3] / np.maximum(np.linalg.norm(m[:3, :3], axis=0), 1e-30) for m in (a, b)]
    turn = np.arccos(np.clip((rows[0] * rows[1]).sum(0), -1, 1)).max()
    return 1 + int(turn / TURN) if turn > 1e-6 else 1


def first_touch(position, wanted, volume, frame_start):
    """(m,) the frame at which the volume first touches each position, NEVER where it does not or where wanted is
    False. Between two frames the whole way counts, however fast it is; a touch there belongs to the later frame"""
    touched = np.full(len(position), NEVER, np.int64)
    open_, before = np.flatnonzero(wanted), None
    for k, world in enumerate(volume.world):
        if k and (world == volume.world[k - 1]).all():
            continue                                    # it stands: what it touches is open already
        steps = _steps(volume.world[k - 1], world) if k else 1
        for step in range(1, steps + 1):
            t = step / steps
            here = _local(world if step == steps else volume.world[k - 1] * (1 - t) + world * t, position[open_])
            if here is not None:
                hit = _touches(volume.shape, here if before is None else before, here)
                touched[open_[hit]] = frame_start + k
                open_, here = open_[~hit], here[~hit]
            before = here
        if not len(open_):
            break
    return touched


def release_frames(position, breakable, volumes, frame_start):
    """(m,) the frame at which the volumes that only release open each connection, NEVER where nothing touches it"""
    position = np.asarray(position, float).reshape(-1, 3)
    out = np.full(len(position), NEVER, np.int64)
    for index, volume in enumerate(volumes):
        if volume.push:
            continue
        touched = first_touch(position, breakable, volume, frame_start)
        rows = touched < NEVER
        late = volume.delay + np.random.default_rng([volume.seed, index]).integers(0, volume.spread + 1, len(position))
        out[rows] = np.minimum(out[rows], touched[rows] + late[rows])
    return out


def hit_frames(samples, first, centre, radius, volumes, frame_start):
    """(n,) the frame at which a pushing volume runs into each part. samples: points on the surface of all parts,
    those of part i from first[i] to first[i + 1], in sim space like the centres; radius: (n,) of the parts"""
    out = np.full(len(centre), NEVER, np.int64)
    owner = np.repeat(np.arange(len(centre)), np.diff(first))
    for volume in volumes:
        if not volume.push:
            continue
        size = np.linalg.norm(volume.world[:, :3, :3], axis=1)                  # (frames, 3) half lengths
        if (size <= 0).any():
            continue
        world = np.array(volume.world, float)
        world[:, :3, :3] *= np.maximum(1 - DEEP_MM / size, THIN)[:, None]
        # only parts that come near its way at all: it is inside a ball around its origin, on straight ways
        reach = np.linalg.norm(size, axis=1).max() if volume.shape == "BOX" else size.max()
        a, way = world[:, :3, 3], np.diff(world[:, :3, 3], axis=0, append=world[-1:, :3, 3])
        close = np.zeros(len(centre), bool)
        for start, go in zip(a, way, strict=True):
            t = np.clip((centre - start) @ go / max(go @ go, 1e-12), 0, 1)
            close |= np.linalg.norm(centre - start - t[:, None] * go, axis=1) <= reach + radius
        touched = first_touch(samples, close[owner], Volume(volume.shape, world), frame_start)
        part = np.full(len(centre), NEVER, np.int64)
        np.minimum.at(part, owner, touched)
        rows = part < NEVER
        out[rows] = np.minimum(out[rows], np.maximum(part[rows] - EARLY, frame_start) + volume.delay)
    return out


def break_frames(pairs, touch, hit, unit, firm, stands=None):
    """(m,) the frame each connection opens at. touch: (m,) by volumes that only release; hit: (n,) of the parts; unit:
    (n,) what leaves together: its first hit opens everything that holds it; firm: (m,) never opens; stands: (n,) cannot leave, a hit on
    it opens nothing: what is fastened to it would fall, however far from the hit"""
    pairs, unit = np.asarray(pairs).reshape(-1, 2), np.asarray(unit)
    leave = np.full(unit.max(initial=0) + 1, NEVER, np.int64)
    np.minimum.at(leave, unit, hit)
    if stands is not None:
        leave[unit[stands]] = NEVER
    a, b = unit[pairs[:, 0]], unit[pairs[:, 1]]
    out = np.minimum(np.where(a != b, np.minimum(leave[a], leave[b]), NEVER), touch)
    return np.where(firm, NEVER, out)


def apply_overrides(break_frame, pairs, overrides):
    """overrides: {(i, j): frame}; every row of that pair gets the frame (NEVER and FROM_START too)"""
    out = np.array(break_frame, np.int64)
    wanted = {(min(pair), max(pair)): frame for pair, frame in overrides.items()}
    if wanted:
        for row, pair in enumerate(np.asarray(pairs).tolist()):
            if tuple(pair) in wanted:
                out[row] = wanted[tuple(pair)]
    return out
