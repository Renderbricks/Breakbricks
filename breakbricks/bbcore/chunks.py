"""Which parts hang together at which frame."""
from dataclasses import dataclass

import numpy as np

from .constants import NEVER
from .net import components


@dataclass(frozen=True)
class Plan:
    frames: np.ndarray      # (k,) int64 ascending; frames[0] is the first frame
    labels: np.ndarray      # (k, n) int32: the chunk of every part from frames[i] until frames[i + 1]
    dynamic: np.ndarray     # (k, n) bool: the chunk holds no anchored part, so it moves


def plan(n_parts, pairs, break_frame, anchored, frame_start, frame_end, anchor_until=None):
    """A connection with break frame b is closed before b and open from b on; the pose at b is still the old chunk's.
    anchor_until: per part the frame at which its anchor ends (default: never). An entry is added only where the
    chunks, or which of them move, change."""
    until = np.full(n_parts, NEVER, np.int64) if anchor_until is None else np.asarray(anchor_until, np.int64)
    until = np.where(anchored, until, frame_start)
    events = np.unique(np.concatenate([break_frame, until]))
    frames = [frame_start] + events[(events > frame_start) & (events <= frame_end)].tolist()
    kept, labels, dynamic = [], [], []
    for frame in frames:
        label = components(n_parts, pairs[break_frame > frame])
        held = np.zeros(label.max(initial=0) + 1, bool)
        held[label[until > frame]] = True
        moves = ~held[label]
        if not kept or (label != labels[-1]).any() or (moves != dynamic[-1]).any():
            kept.append(frame)
            labels.append(label)
            dynamic.append(moves)
    return Plan(np.array(kept, np.int64), np.array(labels, np.int32).reshape(-1, n_parts),
                np.array(dynamic, bool).reshape(-1, n_parts))
