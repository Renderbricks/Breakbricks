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


def _inside(shape, world, position):
    """Which positions lie in the volume"""
    if abs(np.linalg.det(world[:3, :3])) < 1e-12:
        return np.zeros(len(position), bool)
    local = np.linalg.solve(world[:3, :3], (position - world[:3, 3]).T)
    if shape == "BOX":
        return (np.abs(local) <= 1).all(0)
    return (local * local).sum(0) <= 1


def release_frames(position, breakable, volumes, frame_start, substeps=4):
    """(m,) the frame at which each connection opens, NEVER where nothing touches it. Between two frames the volume
    is looked at substeps times; a touch there counts for the later frame."""
    position = np.asarray(position, float).reshape(-1, 3)
    out = np.full(len(position), NEVER, np.int64)
    for index, volume in enumerate(volumes):
        touched = np.full(len(position), NEVER, np.int64)
        open_ = np.flatnonzero(breakable)
        for k in range(len(volume.world)):
            moments = [1.0] if k == 0 else [s / substeps for s in range(1, substeps + 1)]
            for t in moments:
                world = volume.world[k] if t == 1.0 else volume.world[k - 1] * (1 - t) + volume.world[k] * t
                hit = _inside(volume.shape, world, position[open_])
                touched[open_[hit]] = frame_start + k
                open_ = open_[~hit]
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
