"""What sits in what while the model is whole: studs under the parts that cover them, and parts that reach into each
other. Neither may push before it has come free.

Covered studs are simply not there (covers). Parts that overlap wear a colour, one of 30 bits of the engine's collision
groups, and leave out the colours of their partners (colour, masks). Two strangers may then be blind for each other, too,
but only while one of them still sits in its partner; colour() keeps such pairs few and blind() counts them."""
import numpy as np

from . import poses as P

NESTED = 0.1                # mm two parts reach into each other at least: less lies within the gap of their pieces
COLOURS = 30
PLAIN, OBSTACLE, _COLOUR = 0, 1, 2      # bits: a part without partner, an obstacle, the first colour
ALL = 0xFFFFFFFF
_TURN = np.arange(8) * np.pi / 4
_TEN = np.arange(10) * np.pi / 5
# a stud along +Y with its foot at the origin, a little smaller than it is (2.4 and 1.8)
STUD_RING = np.array([[2.3 * np.cos(a), h, 2.3 * np.sin(a)] for a in _TURN for h in (0.1, 0.9, 1.7)]
                     + [[0, h, 0] for h in (0.1, 0.9, 1.7)])
STUD_HULL = np.array([[2.35 * np.cos(a), h, 2.35 * np.sin(a)] for a in _TEN for h in (-0.04, 1.75)])


def stud_points(stud, local):
    """Points given for a stud along +Y, put on a stud (6,): foot and unit axis"""
    foot, up = np.asarray(stud, float)[:3], np.asarray(stud, float)[3:]
    side = np.cross(up, [1.0, 0, 0] if abs(up[0]) < 0.9 else [0, 1.0, 0])
    side /= np.linalg.norm(side)
    return local @ np.stack([side, up, np.cross(side, up)]) + foot


def covers(stud, stud_part, planes, piece_part, box_min, box_max):
    """(c, 3) int32 sorted: part, its stud number, the part that covers it: a point of the stud lies in a piece of it.
    planes, box_min, box_max: per piece"""
    stud = np.asarray(stud, float).reshape(-1, 6)
    rings = np.array([stud_points(s, STUD_RING) for s in stud]).reshape(len(stud), -1, 3)
    low, high = rings.min(1), rings.max(1)
    number = np.arange(len(stud)) - np.searchsorted(stud_part, stud_part, "left")
    found = set()
    for start in range(0, len(stud), 1000):
        block = slice(start, start + 1000)
        close = ((low[block, None] < box_max) & (high[block, None] > box_min)).all(2)
        close &= stud_part[block, None] != piece_part
        for s, k in np.argwhere(close).tolist():
            s += start
            p = planes[k]
            if (rings[s] @ p[:, :3].T + p[:, 3] <= 0).all(1).any():
                found.add((int(stud_part[s]), int(number[s]), int(piece_part[k])))
    return np.array(sorted(found), np.int32).reshape(-1, 3)


def nested_pairs(pieces, piece_part, engine, depth=NESTED):
    """(p, 2) int32 sorted, first < second: parts with pieces more than depth mm in each other"""
    pairs, deep, _ = engine.contacts(pieces, 0.0)
    pairs = np.sort(np.asarray(piece_part)[pairs[deep > depth]], axis=1)
    return np.unique(pairs[pairs[:, 0] != pairs[:, 1]], axis=0).astype(np.int32).reshape(-1, 2)


def near_parts(box_min, box_max, who, reach=40.0):
    """{part: sorted parts} among who: boxes at most reach mm apart. What is farther hardly meets before it is free"""
    who = np.asarray(who)
    return {int(p): who[((box_min[who] - reach <= box_max[p]) & (box_max[who] + reach >= box_min[p])).all(1)
                        & (who != p)].tolist() for p in who}


def _partners(nested):
    out = {}
    for a, b in np.asarray(nested).tolist():
        out.setdefault(a, set()).add(b)
        out.setdefault(b, set()).add(a)
    return out


def colour(n_parts, nested, near):
    """(n,) int8: the colour of every part that sits in another one, -1 for the rest. Parts with the most partners
    first; each takes the colour that makes the fewest strangers near it blind"""
    out = np.full(n_parts, -1, np.int8)
    partners = _partners(nested)
    ignores = {p: set() for p in partners}              # the colours a part does not see
    used = np.zeros(COLOURS, np.int64)
    for p in sorted(partners, key=lambda p: (-len(partners[p]), p)):
        cost = np.zeros(COLOURS, np.int64)
        for q in sorted(partners[p]):                   # q will not see the colour of p: whom does that hide?
            for x in near.get(q, ()):
                if out[x] >= 0 and x not in partners[q]:
                    cost[out[x]] += 1
        for a in near.get(p, ()):                       # who does not see a colour p could take?
            if a not in partners[p]:
                for k in ignores[a]:
                    cost[k] += 1
        k = int(np.lexsort([np.arange(COLOURS), used, cost])[0])
        out[p] = k
        used[k] += 1
        for q in partners[p]:
            ignores[q].add(k)
    return out


def masks(colour, nested):
    """(member, see), (n,) uint32 each, for the pairs that still sit in each other. Two things meet where each sees a
    bit the other is a member of"""
    colour = np.asarray(colour).astype(np.int64)
    member = np.where(colour < 0, 1 << PLAIN, 1 << (_COLOUR + np.maximum(colour, 0))).astype(np.uint32)
    see = np.full(len(colour), ALL, np.uint32)
    if len(nested):
        a, b = np.asarray(nested).T
        np.bitwise_and.at(see, a, ~member[b])
        np.bitwise_and.at(see, b, ~member[a])
    return member, see


def blind(colour, nested, near):
    """How many pairs of strangers near each other do not meet while everything is whole"""
    member, see = masks(colour, nested)
    partners = _partners(nested)
    return sum(1 for a in partners for b in near.get(a, ())
               if a < b and b not in partners[a] and not (member[a] & see[b] and member[b] & see[a]))


def apart(corners_a, planes_a, corners_b, planes_b, tol=0.05):
    """Whether two parts have come out of each other: for each pair of their pieces a face of one has the other in
    front of it, up to tol mm"""
    for ca, pa in zip(corners_a, planes_a, strict=True):
        for cb, pb in zip(corners_b, planes_b, strict=True):
            if not ((cb @ pa[:, :3].T + pa[:, 3]).min(0).max() >= -tol
                    or (ca @ pb[:, :3].T + pb[:, 3]).min(0).max() >= -tol):
                return False
    return True


class Nest:
    """What still sits in what during a run. look() is asked once per frame"""
    MOVED_MM, MOVED_TURN = 0.05, 2e-3       # less: a pair is as it was and nothing has to be worked out
    DEEP = 0.03                             # mm: a stud with no point deeper in the other part is free

    def __init__(self, corners, planes, studs, nested, colour, cover, whole):
        """corners, planes: per part its pieces, in the part's frame; studs: per part (s, 6); nested, colour, cover: as
        above; whole: (n, 7) poses in which they were found"""
        self._corners, self._planes, self._studs, self._colour = corners, planes, studs, np.asarray(colour)
        self.covered = [np.zeros(len(s), np.int64) for s in studs]      # by how many parts
        under = {}
        for part, stud, other in np.asarray(cover).tolist():
            under.setdefault((part, other), []).append(stud)
            self.covered[part][stud] += 1
        self._under = list(under.values())
        self._covers = np.array(list(under), np.int64).reshape(-1, 2)
        self._nested = np.asarray(nested, np.int64).reshape(-1, 2)
        self._whole = [P.relative(whole[pairs[:, 0]], whole[pairs[:, 1]]) for pairs in (self._covers, self._nested)]
        self.member, self.see = masks(self._colour, self._nested)

    def look(self, pose):
        """([(part, stud)] that came free, [part] whose member and see changed) with the parts at these poses"""
        free, changed = [], set()
        if len(self._covers):
            now, moved = self._moved(self._covers, self._whole[0], pose)
            keep = np.ones(len(self._covers), bool)
            for k in moved:
                part, other = self._covers[k].tolist()
                still = [s for s in self._under[k] if self._sits(self._studs[part][s], now[k], other)]
                for s in set(self._under[k]) - set(still):
                    self.covered[part][s] -= 1
                    if not self.covered[part][s]:
                        free.append((part, s))
                self._under[k], keep[k] = still, bool(still)
            self._covers, self._whole[0] = self._covers[keep], self._whole[0][keep]
            self._under = [u for u, k in zip(self._under, keep, strict=True) if k]
        if len(self._nested):
            now, moved = self._moved(self._nested, self._whole[1], pose)
            keep = np.ones(len(self._nested), bool)
            for k in moved:
                a, b = self._nested[k].tolist()
                if self._apart(a, b, now[k]):
                    keep[k] = False
                    changed |= {a, b}
            if changed:
                self._nested, self._whole[1] = self._nested[keep], self._whole[1][keep]
                self.member, self.see = masks(self._colour, self._nested)
        return sorted(free), sorted(changed)

    def _moved(self, pairs, was, pose):
        now = P.relative(pose[pairs[:, 0]], pose[pairs[:, 1]])
        turn = P.multiply(P.conjugate(was[:, 3:]), now[:, 3:])[:, 1:]
        off = (np.abs(now[:, :3] - was[:, :3]).max(1) > self.MOVED_MM) | (np.abs(turn).max(1) > self.MOVED_TURN)
        return now, np.flatnonzero(off).tolist()

    def _sits(self, stud, other_pose, other):
        """Whether the stud is in a piece of the part that stands at other_pose in the stud's part"""
        ring = stud_points(stud, STUD_RING)
        ring = P.rotate(P.conjugate(other_pose[None, 3:]), ring - other_pose[:3])
        return any((ring @ p[:, :3].T + p[:, 3] <= -self.DEEP).all(1).any() for p in self._planes[other])

    def _apart(self, a, b, b_pose):
        turn, at = P.matrices(b_pose)[:3, :3], b_pose[:3]
        corners = [c @ turn.T + at for c in self._corners[b]]
        planes = [np.c_[p[:, :3] @ turn.T, p[:, 3] - p[:, :3] @ turn.T @ at] for p in self._planes[b]]
        return apart(self._corners[a], self._planes[a], corners, planes)


def stud_pose(stud):
    """(7,) where STUD_HULL has to be put"""
    place = np.eye(4)
    place[:3, :3] = stud_points(np.r_[0, 0, 0, np.asarray(stud, float)[3:]], np.eye(3)).T
    place[:3, 3] = np.asarray(stud, float)[:3]
    return P.from_matrices(place)
