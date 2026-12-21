"""An LDraw model as it stands in the scene: which part every object is, where it is, its mesh. Start reading at read().

No model file and no LDraw library is needed: the number of a part leads to its connection points (points.py), its
mesh gives the shapes. The mesh of a part is in the part's own LDraw frame (y down), whatever importer made it; only
the unit differs."""
import re
from dataclasses import dataclass

import numpy as np

from . import model as M
from . import net as N
from . import shapes as S

IN_NAME = re.compile(r"^(?:\d+_)?(.+?\.dat)(?:\.\d{3,})?$", re.IGNORECASE)      # 00012_3001.dat, 3001.dat.001
REAL_LDU = 0.0004                                   # world units: an LDU is 0.4 mm, Blender's unit a metre
TURN = np.array([[1, 0, 0], [0, 0, -1], [0, 1, 0]], float)                      # model space, Y up -> world, Z up
NO_POINTS = 3                                       # net.Net.reason
HEAVY = 100_000                                     # vertices; heavier meshes are handled without their studs
THIN = 0.4                                          # mm; what is flatter collides as a box of this thickness
AGREE = 3                                           # so many parts or connections must say the same of the size
SITS = 4.0                                          # LDU; a stud this close to a hole may sit in it
SURE = 10                                           # so many connections, and nobody asks the single parts any more
MANY = 5                                            # parts with points; not one connection among them is an error
BOX = np.array([[0, 1, 3], [0, 3, 2], [4, 6, 7], [4, 7, 5], [0, 4, 5], [0, 5, 1], [2, 3, 7], [2, 7, 6], [0, 2, 6],
                [0, 6, 4], [1, 5, 7], [1, 7, 3]])


def part_name(ref, name):
    """The part file of an object, "" if it is no LDraw part. ref: what its importer noted, name: the object's"""
    if not (isinstance(ref, str) and ref.strip()):
        found = IN_NAME.match(name)
        ref = found.group(1) if found else ""
    return ref.strip().replace("\\", "/").lower()


@dataclass
class Request:
    """What the scene knows of a model. The meshes are in their own units, corner numbers count per mesh"""
    names: list                 # per part: its part file
    world: np.ndarray           # (n, 4, 4) the unbroken parts in the world
    root: np.ndarray            # (4, 4) the model's Empty in the world
    geometry: np.ndarray        # (n,) which mesh
    vertices: np.ndarray        # (V, 3) float32
    triangles: np.ndarray       # (T, 3) int32
    vertex_first: np.ndarray    # (g + 1,)
    triangle_first: np.ndarray

    def mesh(self, g):
        a, b = self.vertex_first[g:g + 2]
        c, d = self.triangle_first[g:g + 2]
        return self.vertices[a:b].astype(float), self.triangles[c:d].astype(np.int64)


@dataclass
class Read:
    model: M.Model
    model_to_world: np.ndarray  # (4, 4) model space mm -> world
    mm_per_unit: float
    ldu_from: str               # what told the size of an LDU: connections, meshes, real size
    stretched: list             # numbers of the parts that are stretched: they have no connections
    mirrored: int               # how many parts are mirrored


def save_request(path, names, world, root, geometry, meshes):
    """meshes: [(vertices (k, 3), triangles (t, 3))]"""
    def first(k):
        return np.r_[0, np.cumsum([len(mesh[k]) for mesh in meshes], dtype=np.int64)]
    np.savez(path, kind="ldraw", names=np.array(names, str), world=np.asarray(world, float),
             root=np.asarray(root, float), geometry=np.asarray(geometry, np.int32),
             vertices=np.concatenate([v for v, _ in meshes]).astype(np.float32),
             triangles=np.concatenate([t for _, t in meshes]).astype(np.int32),
             vertex_first=first(0), triangle_first=first(1))


def load_request(path):
    with np.load(path) as data:
        found = {name: data[name] for name in data.files if name != "kind"}
    found["names"] = found["names"].tolist()
    return Request(**found)


def read(request, table, fits):
    """The model in its own space (mm, Y up, origin at its Empty) and the way back to the world. table: points.load,
    fits: ldraw_snap.fits"""
    size, own, mirrored = sizes(request.world)
    turn = request.world[:, :3, :3] / size
    stretch = {}
    for i in np.flatnonzero(own):                       # its stretch goes into its mesh, what is left is a turn
        u, amount, v = np.linalg.svd(turn[i])
        turn[i], stretch[i] = u @ v, v.T @ (amount[:, None] * v)
    known = [None if i in stretch else table.get(name) for i, name in enumerate(request.names)]
    points = _points(known, turn)
    ldu, ldu_from = _ldu(request, size, known, points, fits)
    mm, origin = 0.4 / ldu, request.root[:3, 3]
    matrix = np.tile(np.eye(4), (len(turn), 1, 1))
    matrix[:, :3, :3] = TURN.T @ turn
    matrix[:, :3, 3] = (request.world[:, :3, 3] - origin) @ TURN * mm
    kinds, geometry, bodies, faces, stands = {}, [], [], [], []
    for i, g in enumerate(request.geometry.tolist()):
        key = (g, i) if i in stretch else (g, bool(known[i]))
        if key not in kinds:
            kinds[key] = len(bodies)
            vertices, triangles = request.mesh(g)
            vertices *= mm * size
            if i in stretch:
                vertices = vertices @ stretch[i].T
            studs = M._one_per_place([(0.4 * np.array(p.start), M._unit(np.array(p.axis))) for p in known[i] or ()
                                      if is_stud(p)])
            body, *whole = body_of(vertices, triangles, [(s[:3], s[3:]) for s in studs])
            bodies.append(body)
            faces.append(tuple(whole))
            stands.append(studs)
        geometry.append(kinds[key])
    at = request.world[points.owner, :3, 3] - origin
    placed = (points.owner, (at @ TURN * mm + points.start @ TURN * 0.4) / N.LDU_TO_MM,
              points.axis @ TURN * np.sign(N.LDU_TO_MM), points.length, points.connector, points.kind)
    reason = np.array([0 if found else NO_POINTS for found in known], np.uint8)
    model = M.Model({}, {}, table, request.names, np.array(geometry), bodies, faces, stands, matrix, placed, reason)
    to_world = np.eye(4)
    to_world[:3, :3], to_world[:3, 3] = TURN / mm, origin
    return Read(model, to_world, mm, ldu_from, np.flatnonzero(own).tolist(), int(mirrored.sum()))


# -- meshes -------------------------------------------------------------------------------------------------------
def body_of(vertices, triangles, studs):
    """(vertices without studs, vertices, triangles) of a part, mm. A heavy mesh is one whose studs carry a logo each:
    every triangle that lies wholly in a stud goes, a stud stands on a closed face. What is flat gets a box to collide
    with"""
    if len(vertices) < 4 or np.ptp(vertices, axis=0).min() < THIN:
        low, high = (vertices.min(0), vertices.max(0)) if len(vertices) else (np.zeros(3), np.zeros(3))
        more = np.maximum(THIN - (high - low), 0) / 2
        corners = np.array([[x, y, z] for x in (0, 1) for y in (0, 1) for z in (0, 1)]) * (high - low + 2 * more)
        corners += low - more
        return corners, corners, BOX
    if len(vertices) > HEAVY:
        left = triangles[~S.stud_vertices(vertices, studs)[triangles].all(1)]
        used, left = np.unique(left, return_inverse=True)
        if len(used):
            vertices, triangles = vertices[used], left.reshape(-1, 3)
    return S.strip_studs(vertices, studs), vertices, triangles


# -- size ---------------------------------------------------------------------------------------------------------
def sizes(world):
    """How large the objects are: (their common scale, (n,) bool stretched or scaled on its own, (n,) bool mirrored)"""
    column = np.linalg.norm(world[:, :3, :3], axis=1)
    size = float(np.median(column))
    own = (np.abs(column - size) > 1e-3 * size).any(1)
    return size, own, np.linalg.det(world[:, :3, :3]) < 0


def _ldu(request, size, known, points, fits):
    """(world units per LDU, what told it). The origins of connected parts tell it exactly, but only from a first guess.
    There are two, from the meshes and the real size: the one that more connections agree with is right. In a small model
    every part has a guess of its own, and the one that connects the most is right; the real size where none is better"""
    extent, span, seen = [], [], set()
    for i, found in enumerate(known):
        if found and request.names[i] not in seen:
            seen.add(request.names[i])
            vertices, _ = request.mesh(request.geometry[i])
            ends = np.array([p.start for p in found]), np.array([p.axis for p in found]) * [[p.length] for p in found]
            extent.append(np.ptp(vertices, axis=0))
            span.append(np.ptp(np.concatenate([ends[0], ends[0] + ends[1]]), axis=0))
    ratio = ratios(np.array(extent).reshape(-1, 3), np.array(span).reshape(-1, 3))
    guess, agree = coarse_ldu(ratio)
    origin, best, most = request.world[:, :3, 3], None, 0
    for first in (guess * size, REAL_LDU) if agree else (REAL_LDU,):
        ldu, votes = exact_ldu(first, origin, points, fits)
        if votes > most:
            best, most = ldu, votes
    if most >= SURE:
        return exact_ldu(best, origin, points, fits)[0], "connections"
    found, last = [], 0.0
    for first, told in [(REAL_LDU, "real size"), (guess * size, "meshes"), *((r * size, "meshes") for r in ratio)]:
        if first > 0 and abs(first / (last or 1) - 1) > 1e-3:
            ldu, votes = exact_ldu(first, origin, points, fits)
            found.append((_links(ldu, origin, points, fits), votes, ldu, "connections" if votes >= AGREE else told))
            last = first
    return max(found, key=lambda row: row[:2])[2:]              # the first of equals


def _links(ldu, origin, points, fits):
    """How many pairs of parts are connected if an LDU is that large"""
    if not len(points.of):
        return 0
    return len(N.link_rows(points.owner, origin[points.owner] / ldu + points.start, points.axis, points.length,
                           points.connector, points.kind, fits)[0])


def ratios(extent, span):
    """Mesh units per LDU as every part alone tells it, sorted; see coarse_ldu"""
    wide = span >= 8
    ratio = np.where(wide, extent / np.where(wide, span, 1), np.inf).min(1, initial=np.inf)
    return np.sort(ratio[np.isfinite(ratio) & (ratio > 0)])


def coarse_ldu(ratio):
    """(mesh units per LDU, about, how many parts agree on it), from ratios(extent, span) - extent: (g, 3) of the meshes,
    span: (g, 3) LDU of the same parts' points. A brick is exactly as high as its points reach, no part is smaller: the
    lowest ratio many parts agree on counts"""
    if not len(ratio):
        return 0.0, 0
    count = np.searchsorted(ratio, ratio * 1.1, "right") - np.arange(len(ratio))
    best = int(np.argmax(count))
    return float(np.median(ratio[best:best + count[best]])), int(count[best])


def exact_ldu(guess, origin, points, fits):
    """(world units per LDU, how many connections say so). A stud that sits in a hole says how far apart the origins of the
    two parts are in LDU; the scene says how far apart they are. Only across the stud's axis: a hole may be deeper than
    the stud is high. origin: (n, 3) world"""
    stud = np.array([is_stud(p) for p in points.of], bool)
    near = N.near_pairs(origin[points.owner] / guess + points.start, SITS)
    near = near[(stud[near[:, 0]] != stud[near[:, 1]]) & (points.owner[near[:, 0]] != points.owner[near[:, 1]])]
    known, connector = {}, points.connector
    for a, b in near.tolist():
        pair = connector[a], connector[b]
        if pair not in known:
            known[pair] = "F" in (pair[0][1], pair[1][1]) and (fits(*pair) or fits(*pair[::-1]))
    near = near[np.array([known[connector[a], connector[b]] for a, b in near.tolist()], bool)]
    a, b = np.where(stud[near[:, 0]][:, None], near, near[:, ::-1]).T
    axis = points.axis[a]
    apart = origin[points.owner[b]] - origin[points.owner[a]]
    units = points.start[a] - points.start[b]
    apart, units = (v - (v * axis).sum(1)[:, None] * axis for v in (apart, units))
    length = (units * units).sum(1)
    far = length >= 64
    apart, units = apart[far], units[far]
    found = (apart * units).sum(1) / length[far]
    good = (np.abs(found / guess - 1) < 0.08) & (np.linalg.norm(apart - found[:, None] * units, axis=1) < 0.5 * guess)
    return (float(np.median(found[good])), int(good.sum())) if good.any() else (guess, 0)


# -- connection points ----------------------------------------------------------------------------------------------
def is_stud(point):
    """A stud, by its shape: a round male end 6 LDU thick and 4 high (model.read asks the same)"""
    kind, gender, shapes, _ = point.connector
    return kind == "SNAP_CYL" and gender == "M" and abs(point.length - 4) < 0.6 and {s[1] for s in shapes} == {6.0}


@dataclass
class Points:
    """All connection points of a model, turned as their parts are, from the part's origin, LDU"""
    owner: np.ndarray
    start: np.ndarray
    axis: np.ndarray
    of: list                    # points.PartPoint

    @property
    def length(self):
        return np.array([p.length for p in self.of], float)

    @property
    def connector(self):
        return [p.connector for p in self.of]

    @property
    def kind(self):
        return [p.kind for p in self.of]


def _points(known, turn):
    """known: per part its points or None, turn: (n, 3, 3)"""
    count = [len(found or ()) for found in known]
    owner, flat = np.repeat(np.arange(len(known)), count), [p for found in known for p in found or ()]
    start, axis = (np.array([getattr(p, name) for p in flat], float).reshape(-1, 3) for name in ("start", "axis"))
    return Points(owner, np.einsum("kij,kj->ki", turn[owner], start), np.einsum("kij,kj->ki", turn[owner], axis), flat)
