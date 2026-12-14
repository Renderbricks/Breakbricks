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


def groups(n_parts, closed_pairs, held):
    """(chunk of every part, whether it moves): what hangs on a held part stands still"""
    label = components(n_parts, closed_pairs)
    stands = np.zeros(label.max(initial=0) + 1, bool)
    stands[label[held]] = True
    return label, ~stands[label]


def as_plan(rows, n_parts):
    """Plan from [(frame, labels, dynamic)]"""
    frames, labels, dynamic = zip(*rows, strict=True) if rows else ((), (), ())
    return Plan(np.array(frames, np.int64), np.array(labels, np.int32).reshape(-1, n_parts),
                np.array(dynamic, bool).reshape(-1, n_parts))


def plan(n_parts, pairs, break_frame, anchored, frame_start, frame_end, anchor_until=None):
    """A connection with break frame b is closed before b and open from b on; the pose at b is still the old chunk's.
    anchor_until: per part the frame at which its anchor ends (default: never). An entry is added only where the
    chunks, or which of them move, change."""
    until = np.full(n_parts, NEVER, np.int64) if anchor_until is None else np.asarray(anchor_until, np.int64)
    until = np.where(anchored, until, frame_start)
    events = np.unique(np.concatenate([break_frame, until]))
    rows = []
    for frame in [frame_start] + events[(events > frame_start) & (events <= frame_end)].tolist():
        labels, dynamic = groups(n_parts, pairs[break_frame > frame], until > frame)
        if not rows or (labels != rows[-1][1]).any() or (dynamic != rows[-1][2]).any():
            rows.append((frame, labels, dynamic))
    return as_plan(rows, n_parts)


def per_frame(plan, frame_start, n_frames):
    """(labels, dynamic), (n_frames, n) each: the chunks on the way to the pose of every frame"""
    row = np.searchsorted(plan.frames, frame_start + np.arange(n_frames), side="left") - 1
    row = np.clip(row, 0, None)
    return plan.labels[row], plan.dynamic[row]
