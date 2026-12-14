"""When connections open: at the first touch of a control volume, or at the frame set by hand."""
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


def release_frames(position, breakable, volumes, frame_start):
    """(m,) the frame at which each connection opens, NEVER where nothing touches it. Between two frames the whole way
    of the volume counts, however fast it is; a touch there belongs to the later frame."""
    position = np.asarray(position, float).reshape(-1, 3)
    out = np.full(len(position), NEVER, np.int64)
    for index, volume in enumerate(volumes):
        touched = np.full(len(position), NEVER, np.int64)
        open_ = np.flatnonzero(breakable)
        before = None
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
        rows = touched < NEVER
        late = volume.delay + np.random.default_rng([volume.seed, index]).integers(0, volume.spread + 1, len(position))
        out[rows] = np.minimum(out[rows], touched[rows] + late[rows])
    return out


def apply_overrides(break_frame, pairs, overrides):
    """overrides: {(i, j): frame}; every row of that pair gets the frame (NEVER and FROM_START too)"""
    out = np.array(break_frame, np.int64)
    wanted = {(min(pair), max(pair)): frame for pair, frame in overrides.items()}
    if wanted:
        for row, pair in enumerate(np.asarray(pairs).tolist()):
            if tuple(pair) in wanted:
                out[row] = wanted[tuple(pair)]
    return out
