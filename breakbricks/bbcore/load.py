"""What a knock asks of every connection inside a rigid chunk. Start reading at standards().

The physics engine moves a chunk as one body and knows nothing of its inside. Here the chunk is a net of springs, one
per connection: the knocks from outside, minus what moves the chunk as a whole, are spread over the net so that every
part is in balance. What a spring carries is what its studs have to hold. The idea comes from Physika (see CREDITS.md),
the code is our own. Units: mm, N, N mm, tonnes (g * 1e-6), so that N = t * mm/s2."""
from dataclasses import dataclass, replace

import numpy as np

from .constants import KIND

KR = 64.0                   # mm2: a connection resists turning as if its studs stood 8 mm apart
DENSE = 60                  # so many parts are left for one dense matrix at the end
TAU = 0.004                 # s: a knock lasts this long (run 261220_impact_load)
GRAVITY = 9810.0            # mm/s2
WAYS = 24                   # directions of the standard knock
KNOCK_SHARE = 0.9           # the standard knock is what so many of all connections, over all directions, get along with
UP = np.array([0.0, 1, 0])  # of a model in its own space
FOOT_MM = 1.0               # parts that reach down this close to the lowest point carry the model
CARRIES = 3.0               # a connection holds at least so many times what the model's own weight asks of it
SOFTEST, STEPS = 8.0, 32.0  # slider 0: holds 8 standard knocks, slider 1: 32 times less
STUD, PIN, AXLE = (KIND.index(kind) for kind in ("stud", "pin/bar", "axle"))


@dataclass(frozen=True)
class Joints:
    """The connections of a model and the parts they hold, all at rest in one space"""
    pairs: np.ndarray       # (m, 2) int
    kind: np.ndarray        # (m,) uint8, constants.KIND
    count: np.ndarray       # (m,) float: studs of the connection
    at: np.ndarray          # (m, 3) mm: its middle
    way: np.ndarray         # (m, 3): the way the second part comes off, a unit vector or 0 (unknown)
    centre: np.ndarray      # (n, 3) mm
    mass: np.ndarray        # (n,) t
    spin2: np.ndarray       # (n,) mm2: radius of gyration, squared
    radius: np.ndarray      # (n,) mm
    least: np.ndarray | None = None         # (m,) N per stud it holds in any case (standards); None: 0


def joints_of(net, shapes):
    """In model space"""
    way = net.way.astype(float)
    size = np.linalg.norm(way, axis=1, keepdims=True)
    return Joints(net.pairs, net.kind, net.count.astype(float), net.position.astype(float),
                  np.divide(way, size, out=np.zeros_like(way), where=size > 1e-6), shapes.centre.astype(float),
                  shapes.mass * 1e-6, ((shapes.box_max - shapes.box_min) ** 2).sum(1) / 18.0,
                  shapes.radius.astype(float))


def turned(joints, to_sim):
    """The joints of model space in the space of the simulation. A part's own frame there has the axes of sim space at
    rest (model.Shapes.placed), so the loads an engine reads in a part's frame fit these joints however it lies now"""
    turn, at = np.asarray(to_sim, float)[:3, :3].T, np.asarray(to_sim, float)[:3, 3]
    return replace(joints, at=joints.at @ turn + at, centre=joints.centre @ turn + at, way=joints.way @ turn)


def _cross_matrix(v):
    """(k, 3, 3) with M @ w = v x w"""
    out = np.zeros((len(v), 3, 3))
    out[:, 0, 1], out[:, 0, 2], out[:, 1, 2] = -v[:, 2], v[:, 1], -v[:, 0]
    return out - out.transpose(0, 2, 1)


def _turned(blocks):
    return blocks.transpose(0, 2, 1)


def _merged(a, b, block, n):
    """Blocks (a, b) of a symmetric matrix as one block per pair of parts, first < second"""
    block = np.where((a > b)[:, None, None], _turned(block), block)
    key, back = np.unique(np.minimum(a, b) * n + np.maximum(a, b), return_inverse=True)
    out = np.zeros((len(key), 6, 6))
    np.add.at(out, back.reshape(-1), block)
    return key // n, key % n, out


class Solver:
    """The net of one chunk, prepared once; every further load costs little. Six unknowns per part (shift and turn).
    Parts with few neighbours are taken out in rounds, no two neighbours in one round, so that a round is one batch of
    6x6 matrices; the last DENSE parts are one matrix."""

    def __init__(self, centre, pairs, at, count):
        n = len(centre)
        self.a, self.b = pairs[:, 0].astype(np.int64), pairs[:, 1].astype(np.int64)
        arm_a, arm_b = _cross_matrix(at - centre[self.a]), _cross_matrix(at - centre[self.b])
        self.count, self._arm_a, self._arm_b = np.asarray(count, float), arm_a, arm_b

        def moved(arm):                                 # a part's shift and turn -> those of the connection's two ends
            out = np.tile(np.eye(6), (len(arm), 1, 1))
            out[:, :3, 3:] = -arm
            return out
        stiff = self.count[:, None, None] * np.array([1, 1, 1, KR, KR, KR])[:, None]
        of_a, of_b = moved(arm_a), moved(arm_b)
        diagonal = np.zeros((n, 6, 6))
        np.add.at(diagonal, self.a, _turned(of_a) @ (stiff * of_a))
        np.add.at(diagonal, self.b, _turned(of_b) @ (stiff * of_b))
        # a chunk floats, so one part is held. The loads are in balance: the hold carries nothing
        held = int(np.argmax(np.bincount(self.a, minlength=n) + np.bincount(self.b, minlength=n)))
        diagonal[held] += np.eye(6) * np.trace(diagonal[held])
        i, j, beside = _merged(self.a, self.b, -(_turned(of_a) @ (stiff * of_b)), n)
        self._take_out(n, held, diagonal, i, j, beside)

    def _take_out(self, n, held, diagonal, i, j, beside):
        left, rng, self.rounds = np.ones(n, bool), np.random.default_rng(0), []
        while left.sum() > DENSE:
            degree = np.bincount(i, minlength=n) + np.bincount(j, minlength=n)
            few = int(left.sum()) // 8
            limit = max(2, np.partition(degree[left], few)[few])
            rank = degree + rng.random(n) * 0.999
            rank[~left] = rank[held] = np.inf
            least = np.full(n, np.inf)                  # lowest rank among the neighbours
            np.minimum.at(least, i, rank[j])
            np.minimum.at(least, j, rank[i])
            go = left & (degree <= limit) & (rank < least)
            if not go.any():
                break
            i, j, beside = self._round(n, go, diagonal, i, j, beside)
            left[go] = False
        self.last = np.flatnonzero(left)
        m, place = len(self.last), np.zeros(n, np.int64)
        place[self.last] = np.arange(m)
        dense = np.zeros((m, m, 6, 6))
        dense[np.arange(m), np.arange(m)] = diagonal[self.last]
        dense[place[i], place[j]], dense[place[j], place[i]] = beside, _turned(beside)
        self.inverse = np.linalg.inv(dense.transpose(0, 2, 1, 3).reshape(6 * m, 6 * m))

    def _round(self, n, go, diagonal, i, j, beside):
        """Takes the parts go out of the matrix; what they tied together is tied directly. Returns the rest"""
        first, second = go[i], go[j]
        out = np.concatenate([i[first], j[second]])     # the part that goes ...
        to = np.concatenate([j[first], i[second]])      # ... and its neighbour
        block = np.concatenate([beside[first], _turned(beside[second])])
        order = np.argsort(out, kind="stable")
        out, to, block = out[order], to[order], block[order]
        parts, inverse = np.flatnonzero(go), np.zeros((n, 6, 6))
        inverse[parts] = np.linalg.inv(diagonal[parts])
        weight = inverse[out] @ block
        self.rounds.append((parts, inverse[parts], out, to, weight))
        start = np.searchsorted(out, out, "left")       # all pairs of neighbours of one part
        many = np.searchsorted(out, out, "right") - start
        x = np.repeat(np.arange(len(out)), many)
        y = np.arange(many.sum()) - np.repeat(np.cumsum(many) - many, many) + start[x]
        once = to[x] <= to[y]
        x, y = x[once], y[once]
        tie, own, stay = -(_turned(block[x]) @ weight[y]), to[x] == to[y], ~(first | second)
        np.add.at(diagonal, to[x[own]], tie[own])
        return _merged(np.concatenate([i[stay], to[x[~own]]]), np.concatenate([j[stay], to[y[~own]]]),
                       np.concatenate([beside[stay], tie[~own]]), n)

    def solve(self, load):
        """(k, 6) N and N mm on every part about its centre, in balance -> force (r, 3) N, moment (r, 3) N mm that pull
        the second part of each connection back to the first. Or (k, 6, q): q loads at once, q last in the results"""
        one = load.ndim == 2
        rest = load[:, :, None].copy() if one else load.copy()
        moved = np.zeros_like(rest)
        for _parts, _inverse, out, to, weight in self.rounds:
            np.subtract.at(rest, to, _turned(weight) @ rest[out])
        moved[self.last] = (self.inverse @ rest[self.last].reshape(len(self.inverse), -1)).reshape(
            len(self.last), 6, -1)
        for parts, inverse, out, to, weight in reversed(self.rounds):
            moved[parts] = inverse @ rest[parts]
            np.subtract.at(moved, out, weight @ moved[to])
        shift, turn = moved[:, :3], moved[:, 3:]
        force = (shift[self.b] - self._arm_b @ turn[self.b]) - (shift[self.a] - self._arm_a @ turn[self.a])
        force, moment = (v * self.count[:, None, None] for v in (force, KR * (turn[self.b] - turn[self.a])))
        return (force[..., 0], moment[..., 0]) if one else (force, moment)


def _whole(centre, mass, spin2):
    """(mass, arms of the parts about the centre of mass, inverse moment of inertia) of a chunk"""
    arm = centre - (centre * mass[:, None]).sum(0) / mass.sum()
    inertia = np.eye(3) * ((arm ** 2).sum(1) @ mass + mass @ spin2) - (arm * mass[:, None]).T @ arm
    return mass.sum(), arm, np.linalg.inv(inertia)


def left_over(force, torque, centre, mass, spin2):
    """(k, 6): what the connections have to carry: the loads minus the share every part needs to move with the chunk"""
    total, arm, inverse = _whole(centre, mass, spin2)
    push = force.sum(0) / total
    spin = inverse @ (torque + np.cross(arm, force)).sum(0)
    return np.concatenate([force - mass[:, None] * (push + np.cross(spin, arm)),
                           torque - (mass * spin2)[:, None] * spin], 1)


def use(force, moment, way, kind, count):
    """(r,) N per stud a connection has to hold. A rule of thumb, not a measurement: studs give way to pull and to
    prying, not to pressure, and hold four times as much sideways; pins and axles slide along their axis"""
    pull = (force * way).sum(1)
    side = np.linalg.norm(force - pull[:, None] * way, axis=1)
    pry = np.linalg.norm(moment, axis=1) / (4 * np.sqrt(count) + 4)
    stud = np.maximum(np.maximum(pull + pry, 0), side / 4) / count
    slide = np.maximum(np.abs(pull), side / 10) / (2 * count)
    other = (np.linalg.norm(force, axis=1) + pry) / (2 * count)
    known = (way != 0).any(1)
    return np.where(known & (kind == STUD), stud, np.where(known & ((kind == PIN) | (kind == AXLE)), slide, other))


def reach(solver, centre, mass, spin2, way, kind, count, share=1.0, at_once=600):
    """(k, 6): the most that 1 N (1 N mm) on one part, along one axis, can ask of any connection. use() is convex and
    grows in proportion, so a load never asks more than the sum of |load| * reach: what is below the hold need not be
    solved at all. share: factor per connection on what it is asked"""
    n = len(centre)
    total, arm, inverse = _whole(centre, mass, spin2)
    cross = _cross_matrix(arm)
    push = np.zeros((3, n, 6))
    push[:, :, :3] = np.eye(3)[:, None] / total
    spin = inverse @ np.concatenate([cross, np.tile(np.eye(3), (n, 1, 1))], 2).transpose(1, 0, 2).reshape(3, -1)
    out = np.zeros(6 * n)
    for start in range(0, 6 * n, at_once):
        column = np.arange(start, min(start + at_once, 6 * n))
        load = np.zeros((n, 6, len(column)))
        load[:, :3] = -mass[:, None, None] * (push.reshape(3, -1)[:, column] - cross @ spin[:, column])
        load[:, 3:] = -(mass * spin2)[:, None, None] * spin[:, column]
        load[column // 6, column % 6, np.arange(len(column))] += 1
        force, moment = (v.transpose(2, 0, 1).reshape(-1, 3) for v in solver.solve(load))
        rows = [np.tile(v, (len(column),) + (1,) * (v.ndim - 1)) for v in (way, kind, count)]
        need = np.maximum(use(force, moment, *rows), use(-force, -moment, *rows))
        out[column] = (need.reshape(len(column), -1) * share).max(1)
    return out.reshape(n, 6)


def standards(joints, low=None):
    """(the standard knock, least): what the model itself says about its connections, both in N per stud.

    The standard knock is what a fall from the model's own length asks: its biggest group of parts lands on the
    outermost part and stands within TAU, once from each of WAYS directions. It makes the slider fit every size.
    least (m,): a model that stands carries itself, whatever the rule of thumb in use() says. So a connection holds at
    least CARRIES times what the weight of its group asks of it, standing on its outermost part in any direction, and
    standing upright on any single one of its feet. low (n,): how far down every part reaches, mm in model space"""
    from .net import components
    least, knock = np.zeros(len(joints.pairs)), 0.0
    group = components(len(joints.centre), joints.pairs)
    size = np.bincount(group)
    for number in np.flatnonzero(size > 1):
        parts, row = np.flatnonzero(group == number), np.flatnonzero(group[joints.pairs[:, 0]] == number)
        solver = Solver(joints.centre[parts], np.searchsorted(parts, joints.pairs[row]), joints.at[row],
                        joints.count[row])
        need, weight = _landings(joints, parts, row, solver)
        least[row] = CARRIES * (need * weight[:, None]).max(0)
        if low is not None:
            feet = np.flatnonzero(low[parts] < low[parts].min() + FOOT_MM)
            least[row] = np.maximum(least[row], CARRIES * _standing(joints, parts, row, solver, feet))
        if number == size.argmax():
            knock = float(np.quantile(need, KNOCK_SHARE))
    return knock, least


def _standing(joints, parts, row, solver, feet, at_once=100):
    """(r,) N per stud: the most that the weight asks when it rests on one of the feet alone"""
    centre, mass, spin2 = joints.centre[parts], joints.mass[parts], joints.spin2[parts]
    most = np.zeros(len(row))
    for start in range(0, len(feet), at_once):
        some = feet[start:start + at_once]
        load = np.zeros((len(some), len(parts), 6))
        for one, foot in zip(load, some, strict=True):
            force = np.zeros_like(centre)
            force[foot] = mass.sum() * GRAVITY * UP
            one[:] = left_over(force, np.zeros_like(centre), centre, mass, spin2)
        force, moment = solver.solve(load.transpose(1, 2, 0))
        for k in range(len(some)):
            most = np.maximum(most, use(force[..., k], moment[..., k], joints.way[row], joints.kind[row],
                                        joints.count[row]))
    return most


def _landings(joints, parts, row, solver):
    """(need (WAYS, r) N per stud in a landing from each direction, (WAYS,) the weight as a share of that knock)"""
    centre, mass, spin2, radius = (v[parts] for v in (joints.centre, joints.mass, joints.spin2, joints.radius))
    way, kind, count = joints.way[row], joints.kind[row], joints.count[row]
    size = ((centre + radius[:, None]).max(0) - (centre - radius[:, None]).min(0)).max()
    speed = np.sqrt(2 * GRAVITY * size)
    total, arm, inverse = _whole(centre, mass, spin2)
    turn = np.arange(WAYS) + 0.5                                    # evenly spread over the sphere
    z, angle = 1 - 2 * turn / WAYS, np.pi * (1 + np.sqrt(5)) * turn
    ups = np.stack([np.sqrt(1 - z * z) * np.cos(angle), np.sqrt(1 - z * z) * np.sin(angle), z], 1)
    need, weight = [], []
    for up in ups:
        first = int((centre @ up - radius).argmin())                # lands first
        lever = np.cross(arm[first] - up * radius[first], up)
        push = speed / TAU / (1 / total + lever @ inverse @ lever)
        force, torque = np.zeros_like(centre), np.zeros_like(centre)
        force[first], torque[first] = push * up, np.cross(-up * radius[first], push * up)
        need.append(use(*solver.solve(left_over(force, torque, centre, mass, spin2)), way, kind, count))
        weight.append(total * GRAVITY / push)
    return np.array(need), np.array(weight)


def hold(share, knock):
    """N per stud at the slider's share (0, 1]: every fifth of the way halves what a connection holds"""
    return SOFTEST * (1 / STEPS) ** share * knock
