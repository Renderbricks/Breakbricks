"""The connections while a simulation runs: what is known to open, what has opened, and the record of it.

Breaks is what the job file carries. Bonds is the live state; the loop in simulate.run() asks it every frame."""
from dataclasses import dataclass

import numpy as np

from . import chunks
from .constants import NEVER


@dataclass(frozen=True)
class Breaks:
    """What is known before the run"""
    pairs: np.ndarray               # (m, 2) int32, rows of the net
    frame: np.ndarray               # (m,) int64: the frame a connection opens at; NEVER, FROM_START
    anchored: np.ndarray            # (n,) bool
    anchor_until: np.ndarray        # (n,) int64: the frame an anchor ends at, NEVER: it does not
    unit: np.ndarray                # (n,) int32: parts with one number leave together
    firm: np.ndarray                # (m,) bool: pressure never opens it
    yields: np.ndarray              # (n,) bool: may give way under pressure
    hold_n: float = 0.0             # the force a standing part holds, N; 0: nothing gives way
    impact_n: float = 0.0           # what a stud holds when a chunk is knocked, N; 0: nothing breaks on impact


def known(n_parts, pairs, frame, anchored, anchor_until=None):
    """Breaks in which nothing gives way"""
    pairs = np.asarray(pairs, np.int32).reshape(-1, 2)
    return Breaks(pairs, np.asarray(frame, np.int64).reshape(-1), np.asarray(anchored, bool),
                  np.full(n_parts, NEVER, np.int64) if anchor_until is None else np.asarray(anchor_until, np.int64),
                  np.arange(n_parts, dtype=np.int32), np.zeros(len(pairs), bool), np.zeros(n_parts, bool))


class Bonds:
    def __init__(self, breaks, frame_start):
        self.breaks, self.first = breaks, frame_start
        self.open = np.zeros(len(breaks.pairs), bool)
        self.opened_at = np.full(len(breaks.pairs), NEVER, np.int64)
        self.on_impact = np.zeros(len(breaks.pairs), bool)
        self.yielded = []                           # (frame, part) in the order it happened
        self.loose = np.zeros(len(breaks.anchored), bool)
        self._over = np.zeros(len(breaks.anchored), bool)      # pressed too hard at the last look
        self._ends = breaks.anchor_until[breaks.anchored]
        self._rows = []                             # (frame, labels, dynamic)

    def due(self, frame):
        """Open what is known to open by this frame. True: the chunks may have changed"""
        rows = ~self.open & (self.breaks.frame <= frame)
        self.open |= rows
        self.opened_at[rows] = np.maximum(self.breaks.frame[rows], self.first)
        return bool(rows.any() or (self._ends == frame).any())

    def give_way(self, force, frame):
        """force: (n,) N on the standing parts. What is pressed harder than it holds, twice running, leaves with its
        unit; one look alone may be the peak of a knock. True: the chunks have changed"""
        b = self.breaks
        over = (force > b.hold_n) & b.yields & ~self.loose
        go, self._over, was = np.flatnonzero(over & self._over), over, len(self.yielded)
        for part in go.tolist():
            if self.loose[part]:
                continue                            # went with another one just now
            mine = b.unit == b.unit[part]
            rows = (mine[b.pairs[:, 0]] != mine[b.pairs[:, 1]]) & ~b.firm & ~self.open
            if not rows.any():
                continue                            # only what is set by hand holds it
            self.open |= rows
            self.opened_at[rows] = frame
            self.loose |= mine
            self.yielded.append((int(frame), part))
        return len(self.yielded) > was

    def knocked(self, rows, frame):
        """rows: (m,) bool, asked for more than they hold. What may open does. True: the chunks may have changed"""
        rows = rows & ~self.breaks.firm & ~self.open
        self.open |= rows
        self.opened_at[rows] = frame
        self.on_impact |= rows
        return bool(rows.any())

    def groups(self, frame):
        """(chunk of every part, whether it moves) from this frame on"""
        b = self.breaks
        labels, dynamic = chunks.groups(len(b.anchored), b.pairs[~self.open], b.anchored & (b.anchor_until > frame))
        if self._rows and self._rows[-1][0] == frame:
            self._rows.pop()
        if not self._rows or (labels != self._rows[-1][1]).any() or (dynamic != self._rows[-1][2]).any():
            self._rows.append((frame, labels, dynamic))
        return labels, dynamic

    def plan(self):
        """chunks.Plan as it happened"""
        return chunks.as_plan(self._rows, len(self.breaks.anchored))
