"""Breaking on impact: from the knocks of every step to the connections that open. Start reading at Impact.look().

A knock counts as its mean over TAU, so the length of the steps does not change what breaks. What a knock asks of the
connections inside a chunk is worked out in load.py; most knocks are so small that a bound on it is enough."""
from dataclasses import dataclass

import numpy as np

from . import load

QUIET_N = 0.05              # contacts below this force are not reported at all
BIG = 300                   # parts: the bound of a bigger chunk costs more than it saves
OFTEN = 8                   # so many times a chunk is solved before its bound pays
PROUD_MM = 3.0              # so far studs may stand out of what radius measures


@dataclass
class _Net:
    """A chunk as it is now"""
    parts: np.ndarray               # sorted
    rows: np.ndarray                # its closed connections
    solver: load.Solver
    reach: np.ndarray | None = None         # load.reach, once it pays
    far: dict | None = None                 # part -> the most that 1 N on it can ask, wherever it meets the part
    solved: int = 0
    last: tuple | None = None               # (force, torque, what they asked) when it was solved last


class Impact:
    def __init__(self, joints, hold, dt, skip=True):
        """joints: load.Joints in sim space at rest; hold: N per stud; dt: s of a step; skip: False solves everything"""
        self.joints, self.hold, self.skip = joints, hold, skip
        least = np.zeros(len(joints.pairs)) if joints.least is None else joints.least
        self.share = hold / np.maximum(hold, least)         # what holds more is asked for less
        self.window = max(1, round(load.TAU / dt))
        self.ring = []                              # the last steps: chunk -> [(part, N, contact)]
        self.nets, self.labels = {}, None
        self.solved = self.skipped = 0

    def look(self, engine, labels, dynamic, bonds, frame):
        """After a step. Opens what the knocks ask too much of: returns the parts that were knocked (n,) bool, or None
        where nothing has opened"""
        if labels is not self.labels:
            self._follow(labels, dynamic, bonds)
        now, of = {}, self._of
        for knock in engine.knocks():
            now.setdefault(of[knock[0]], []).append(knock)
        self.ring = [*self.ring, now][-self.window:]
        over, touched = np.zeros(len(self.joints.pairs), bool), np.zeros(len(labels), bool)
        for chunk in sorted(set().union(*self.ring)):
            net = self.nets.get(chunk)
            if net is None:
                net = self.nets[chunk] = self._net(labels == chunk, bonds)
            need = self._need(net, [knock for step in self.ring for knock in step.get(chunk, ())], engine)
            if need is not None:
                over[net.rows] = need > self.hold
                touched[net.parts] = net.last[0].any(1)
        if not over.any() or not bonds.knocked(over, frame):
            return None
        self.ring = []                              # this knock has done its work
        return touched

    def _follow(self, labels, dynamic, bonds):
        """The chunks have changed: keep the nets of those that have not, and the knocks with their parts"""
        size = np.bincount(labels)
        whole = dynamic & (size[labels] > 1)
        nets = {int(labels[net.parts[0]]): net for net in self.nets.values()
                if whole[net.parts].all() and size[labels[net.parts[0]]] == len(net.parts)
                and (labels[net.parts] == labels[net.parts[0]]).all() and not bonds.open[net.rows].any()}
        self.labels, self._of, self.nets, ring = labels, labels.tolist(), nets, []
        for step in self.ring:
            again = {}
            for knock in (knock for knocks in step.values() for knock in knocks):
                if whole[knock[0]]:
                    again.setdefault(self._of[knock[0]], []).append(knock)
            ring.append(again)
        self.ring = ring

    def _net(self, mine, bonds):
        j, parts = self.joints, np.flatnonzero(mine)
        rows = np.flatnonzero(mine[j.pairs[:, 0]] & mine[j.pairs[:, 1]] & ~bonds.open)
        return _Net(parts, rows, load.Solver(j.centre[parts], np.searchsorted(parts, j.pairs[rows]), j.at[rows],
                                             j.count[rows]))

    def _need(self, net, knocks, engine):
        """(rows,) what the mean of the knocks asks of the connections, to compare with hold; None: less than that"""
        j, parts, rows = self.joints, net.parts, net.rows
        body, way = (j.centre[parts], j.mass[parts], j.spin2[parts]), (j.way[rows], j.kind[rows], j.count[rows])
        share = self.share[rows]
        if self.skip and net.reach is None and net.solved >= OFTEN and len(parts) <= BIG:
            net.reach = load.reach(net.solver, *body, *way, share)
            far = np.linalg.norm(net.reach[:, :3], axis=1) + (j.radius[parts] + PROUD_MM) * np.linalg.norm(
                net.reach[:, 3:], axis=1)
            net.far = dict(zip(parts.tolist(), far.tolist(), strict=True))
        if net.reach is not None and sum(n * net.far[p] for p, n, _ in knocks) < self.hold * self.window:
            self.skipped += 1
            return None
        force, torque = engine.loads(knocks)
        at = np.searchsorted(parts, [knock[0] for knock in knocks])
        force, torque = (np.stack([np.bincount(at, v[:, c], len(parts)) for c in range(3)], 1) / self.window
                         for v in (force, torque))
        if net.reach is not None and net.last is not None:
            more = np.concatenate([np.abs(force - net.last[0]), np.abs(torque - net.last[1])], 1)
            if net.last[2] + (more * net.reach).sum() < self.hold:
                self.skipped += 1
                return None
        need = load.use(*net.solver.solve(load.left_over(force, torque, *body)), *way) * share
        net.last, net.solved = (force, torque, need.max(initial=0)), net.solved + 1
        self.solved += 1
        return need
