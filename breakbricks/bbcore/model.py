"""A .zmbx model as bodies: every part's vertices without studs in model space (mm, Y up), and from them the
collision shapes and the fastening of parts without a known connection.

What collides is a set of convex pieces per part, its studs, and what is known of the model while it is whole: which
studs are covered by a neighbour and which parts reach into each other (nesting.py)."""
import heapq
from dataclasses import dataclass

import numpy as np

from . import _vendor, nesting, pieces
from . import net as N
from . import poses as P
from . import shapes as S

DENSITY = 0.452e-3          # g per mm3 of hull: 2.18 g of a 2x4 brick over its 31.8 x 15.8 x 9.6 mm box
TOUCH_MM = 0.2              # parts this close touch


@dataclass
class Model:
    scene: dict
    parts: dict             # the measured list
    table: dict             # the connection points
    names: list             # per part: its geometry file
    geometry: np.ndarray    # (n,) index into bodies
    bodies: list            # per geometry: (k, 3) vertices without studs in the part's own frame, mm
    faces: list             # per geometry: (vertices (k, 3), triangles (t, 3)) of the whole mesh
    studs: list             # per geometry: (s, 6) foot and unit axis in the part's own frame
    matrix: np.ndarray      # (n, 4, 4) part frame -> model space
    points: tuple           # net.placed_points: owner, start, axis, length, connector, kind
    reason: np.ndarray      # net.placed_points: why a part has no points

    @property
    def n(self):
        return len(self.names)

    def vertices(self, i):
        """The part's body in model space"""
        m = self.matrix[i]
        return self.bodies[self.geometry[i]] @ m[:3, :3].T + m[:3, 3]

    def boxes(self):
        low, high = np.empty((self.n, 3)), np.empty((self.n, 3))
        for i in range(self.n):
            v = self.vertices(i)
            low[i], high[i] = v.min(0), v.max(0)
        return low, high


@dataclass
class Shapes:
    """Points in model space mm, relative to the centre of their part. Everything is sorted by part"""
    piece_points: np.ndarray    # (sum k, 3) float32: corners of all convex pieces
    piece_first: np.ndarray     # (pieces + 1,) where each piece's corners start
    piece_part: np.ndarray      # (pieces,) int32
    stud: np.ndarray            # (s, 6) float32: foot and unit axis
    stud_part: np.ndarray       # (s,) int32
    cover: np.ndarray           # (c, 3) int32: part, number of its stud, the part that covers it
    nested: np.ndarray          # (p, 2) int32: parts that reach into each other
    colour: np.ndarray          # (n,) int8: nesting.colour; written for the files, not read since 0.3.7
    blind: int                  # nesting.blind; written for the files, not read since 0.3.7
    sample_points: np.ndarray   # (q, 3) float32: points on the surface, to find out what hits the part
    sample_first: np.ndarray    # (n + 1,)
    centre: np.ndarray          # (n, 3) model space mm
    mass: np.ndarray            # (n,) g
    radius: np.ndarray          # (n,) mm: farthest corner from the centre
    box_min: np.ndarray         # (n, 3) model space mm, of the body
    box_max: np.ndarray

    @property
    def n(self):
        return len(self.centre)

    def pieces(self, i):
        a, b = np.searchsorted(self.piece_part, [i, i + 1])
        return [self.piece_points[self.piece_first[k]:self.piece_first[k + 1]] for k in range(a, b)]

    def studs(self, i):
        a, b = np.searchsorted(self.stud_part, [i, i + 1])
        return self.stud[a:b]

    def samples(self, i):
        return self.sample_points[self.sample_first[i]:self.sample_first[i + 1]]

    def placed(self, to_sim):
        """The parts as the simulation wants them: (pieces, studs, rest poses (n, 7)). to_sim: (4, 4) rigid, model
        space -> sim space. At rest every part has the rotation zero: pieces and studs themselves are turned."""
        turn = np.asarray(to_sim, float)[:3, :3]
        parts = [[(piece @ turn.T).astype(np.float32) for piece in self.pieces(i)] for i in range(self.n)]
        studs = [np.concatenate([s[:, :3] @ turn.T, s[:, 3:] @ turn.T], 1).astype(np.float32)
                 for s in (self.studs(i) for i in range(self.n))]
        rest = np.zeros((self.n, 7))
        rest[:, :3] = self.centre @ turn.T + np.asarray(to_sim, float)[:3, 3]
        rest[:, 3] = 1
        return parts, studs, rest

    def lowest(self, to_sim):
        """(n,) the height in sim space each part reaches down to, mm; pieces are a gap smaller than what one sees"""
        up, above = np.asarray(to_sim, float)[2, :3], np.asarray(to_sim, float)[2, 3]
        heights = np.minimum.reduceat(self.piece_points @ up, self.piece_first[:-1]) - S.GAP
        owner = self.piece_part
        if len(self.stud):
            tips = [(nesting.stud_points(stud, nesting.STUD_HULL) @ up).min() for stud in self.stud]
            heights, owner = np.concatenate([heights, tips]), np.concatenate([owner, self.stud_part])
        out = np.full(self.n, np.inf)
        np.minimum.at(out, owner, heights)
        return out + self.centre @ up + above


def read(scene, parts, table):
    """The Model of a scene (zmbx.read_scene)"""
    convert = _vendor.load("mb_to_ldraw")
    placed, reason = N.placed_points(scene, parts, table)
    owner, start, axis, length, connector, _kind = placed
    matrix = np.array([part["matrix"] for part in scene["parts"]], float).reshape(-1, 4, 4)
    by_part = {}
    for k, c in enumerate(connector):
        if c[0] == "SNAP_CYL" and c[1] == "M" and abs(length[k] - 4) < 0.6 and {s[1] for s in c[2]} == {6.0}:
            by_part.setdefault(int(owner[k]), []).append(k)
    names, geometry, bodies, faces, stands, seen = [], [], [], [], [], {}
    for i, part in enumerate(scene["parts"]):
        if convert.is_flexible(part):               # bent in Mecabricks: the part brings its own mesh
            key, mesh, extras = part["id"], part["geometry"], {}
            names.append(str(part["configuration"]))
        else:
            version = str(part["version"])
            shown = scene["configurations"][version][part["configuration"]]["geometry"]
            key, extras = (version, shown["file"]), shown.get("extras", {})
            mesh = scene["geometries"][version][shown["file"]]
            names.append(shown["file"])
        if key not in seen:
            seen[key] = len(bodies)
            # studs modelled into the mesh: where the table has one, and under every logo
            back = np.linalg.inv(matrix[i])
            turn = back[:3, :3]
            known = [(turn @ (start[k] * N.LDU_TO_MM) + back[:3, 3], _unit(turn @ (axis[k] * N.LDU_TO_MM)))
                     for k in by_part.get(i, ())]
            logos, knobs = ([(np.array(x["transform"]["position"], float), _matrix(x["transform"]["quaternion"]))
                             for x in extras.get(name, ())] for name in ("logos", "knobs"))
            logos = [(at - 1.8 * turned[:, 1], turned[:, 1]) for at, turned in logos]
            vertices = np.array(mesh["vertices"], float).reshape(-1, 3)
            bodies.append(S.strip_studs(vertices, known + logos))
            faces.append((vertices, triangles(mesh)))
            stands.append(_one_per_place(logos + [(at, turned[:, 1]) for at, turned in knobs] + known))
        geometry.append(seen[key])
    return Model(scene, parts, table, names, np.array(geometry), bodies, faces, stands, matrix, placed, reason)


def _one_per_place(studs, apart=1.0):
    """(s, 6) foot and axis; the logo, the knob and the table tell of the same stud: the first one counts"""
    out = []
    for foot, up in studs:
        if all(np.linalg.norm(foot - other[:3]) > apart for other in out):
            out.append(np.r_[foot, up])
    return np.array(out).reshape(-1, 6)


def triangles(mesh):
    """(t, 3) vertex numbers from the face list of the three.js JSON format 3: every face starts with its type, whose
    bits say what follows (1 quad, 2 material, 4 face uv, 8 vertex uvs, 16 face normal, 32 vertex normals, 64 face
    colour, 128 vertex colours)"""
    faces, layers, out, i = mesh["faces"], len(mesh.get("uvs") or ()), [], 0
    while i < len(faces):
        kind = int(faces[i])
        n = 4 if kind & 1 else 3
        v = faces[i + 1:i + 1 + n]
        out.append((v[0], v[1], v[2]))
        if n == 4:
            out.append((v[0], v[2], v[3]))
        extras = (2, 1), (4, layers), (8, layers * n), (16, 1), (32, n), (64, 1), (128, n)
        i += 1 + n + sum(size for bit, size in extras if kind & bit)
    return np.array(out, np.int64).reshape(-1, 3)


def _unit(v):
    return v / np.linalg.norm(v)


def _matrix(q):
    """(3, 3) of a quaternion as the files have it: x y z w"""
    return P.matrices(np.array([0, 0, 0, q[3], q[0], q[1], q[2]], float))[:3, :3]


def shapes_of(model, engine, progress=None):
    """The collision shapes of a model. engine: the module with hull(), contacts(), ... (engine_rapier)"""
    cut, planes, samples = [], [], []                       # per geometry, in the part's own frame
    for g, (body, (vertices, faces)) in enumerate(zip(model.bodies, model.faces, strict=True)):
        cut.append(pieces.pieces_of(body, vertices, faces, engine))
        planes.append([engine.hull(piece)[1] for piece in cut[g]])
        samples.append(pieces.surface_samples(cut[g], engine))
        if progress:
            progress((g + 1) / len(model.bodies))
    place = [(int(g), m[:3, :3].T, m[:3, 3]) for g, m in zip(model.geometry, model.matrix, strict=True)]
    owner = np.repeat(np.arange(model.n), [len(cut[g]) for g, _, _ in place]).astype(np.int32)
    solid = [piece @ r + t for g, r, t in place for piece in cut[g]]
    walls = [np.c_[p[:, :3] @ r, p[:, 3] - p[:, :3] @ r @ t] for g, r, t in place for p in planes[g]]
    stud_part = np.repeat(np.arange(model.n), [len(model.studs[g]) for g, _, _ in place]).astype(np.int32)
    stud = np.concatenate([np.c_[model.studs[g][:, :3] @ r + t, model.studs[g][:, 3:] @ r] for g, r, t in place])
    cover = nesting.covers(stud, stud_part, walls, owner, np.array([p.min(0) for p in solid]),
                           np.array([p.max(0) for p in solid]))
    nested = nesting.nested_pairs(solid, owner, engine)
    box_min, box_max = model.boxes()
    near = nesting.near_parts(box_min, box_max, np.unique(nested))
    colour = nesting.colour(model.n, nested, near)

    # weight and centre: those of the hull of the whole body, which the limits of the simulation were measured with
    hulls = [engine.hull(S.shrink(engine.hull(body)[0]))[0] for body in model.bodies]
    mass = np.maximum([engine.volume(hull) * DENSITY for hull in hulls], 1e-3)[model.geometry]
    hulls = [hulls[g] @ r + t for g, r, t in place]
    centre = np.array([hull.mean(0) for hull in hulls])
    radius = np.array([np.linalg.norm(hull - c, axis=1).max() for hull, c in zip(hulls, centre, strict=True)])
    stud[:, :3] -= centre[stud_part]
    points, first = _packed([p - centre[i] for p, i in zip(solid, owner.tolist(), strict=True)])
    surface, surface_first = _packed([samples[g] @ r + t - c for (g, r, t), c in zip(place, centre, strict=True)])
    return Shapes(points, first, owner, stud.astype(np.float32), stud_part, cover, nested, colour,
                  nesting.blind(colour, nested, near), surface, surface_first, centre, mass, radius, box_min, box_max)


def _packed(arrays):
    """One float32 array, and where each one starts in it"""
    return np.concatenate(arrays).astype(np.float32), np.r_[0, np.cumsum([len(a) for a in arrays], dtype=np.int64)]


def fasten_loose(model, net):
    """The net with rows for what has no known connection: each loose group to the part whose surface it touches; where
    nothing touches, to the nearest one - a part must not fall only because its connection is unknown."""
    group = N.components(net.n_parts, net.pairs)
    if group.max(initial=0) == 0:
        return net
    low, high = model.boxes()
    meshes = {}

    def mesh(i):
        if i not in meshes:
            vertices, faces = model.faces[model.geometry[i]]
            placed = vertices @ model.matrix[i, :3, :3].T + model.matrix[i, :3, 3]
            meshes[i] = placed, placed[faces], S.along_edges(placed, placed[faces])
        return meshes[i]

    def look(reach):
        """The pairs whose boxes are at most that far apart and that are in different groups"""
        pairs, volume, centre = N.touching(low, high, 2 * reach)
        apart = group[pairs[:, 0]] != group[pairs[:, 1]]
        return pairs[apart], volume[apart], centre[apart]

    def add(rows):
        """The net with these pairs, in the order of the parts: a run must not depend on the order of the search"""
        rows = rows[np.lexsort((pairs[rows, 1], pairs[rows, 0]))]
        return N.with_fastened(net, pairs[rows], centre[rows])

    pairs, volume, centre = look(TOUCH_MM)              # what touches most comes first
    score = np.array([S.score(mesh(i), mesh(j), TOUCH_MM) for i, j in pairs.tolist()])
    order = np.lexsort((-volume, -score))
    order = order[score[order] > 0]
    pairs, centre = pairs[order], centre[order]
    net = add(N.fasten(net.n_parts, net.pairs, pairs, -np.arange(len(pairs))))
    for reach in (TOUCH_MM, 2.0, 20.0, 1e6):            # then what is nearest
        group = N.components(net.n_parts, net.pairs)
        if group.max() == 0:
            break
        pairs, volume, centre = look(reach)
        if reach > 1 and len(pairs) > 200000:
            break
        boxes = np.linalg.norm(np.maximum(0, np.maximum(low[pairs[:, 0]] - high[pairs[:, 1]],
                                                        low[pairs[:, 1]] - high[pairs[:, 0]])), axis=1)
        net = add(_nearest(group, pairs, boxes, volume, reach,      # so far apart the boxes tell enough
                           None if reach == 1e6 else lambda i, j, limit=reach: S.gap(mesh(i), mesh(j), limit)))
    return net


def _nearest(group, pairs, boxes, volume, reach, measure):
    """Rows of pairs that join the groups, the smallest gap first. A gap is measured only when no pair that is still open
    can be nearer: two parts are never closer than their boxes. measure: None where the boxes are enough"""
    parent = list(range(group.max() + 1))

    def root(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x
    ends = group[pairs].tolist()
    queue = [(round(d, 3), measure is not None, -v, k)
             for k, (d, v) in enumerate(zip(boxes.tolist(), volume.tolist(), strict=True))]
    heapq.heapify(queue)
    taken, left = [], len(set(group.tolist())) - 1
    while queue and left:
        gap, guessed, size, k = heapq.heappop(queue)
        a, b = root(ends[k][0]), root(ends[k][1])
        if a == b:
            continue
        if guessed:
            gap = measure(*pairs[k].tolist())
            if gap <= reach:
                heapq.heappush(queue, (round(gap, 3), False, size, k))
            continue
        parent[max(a, b)] = min(a, b)
        taken.append(k)
        left -= 1
    return np.array(sorted(taken), np.int64)


def save_shapes(shapes, path):
    with open(path, "wb") as handle:
        np.savez_compressed(handle, **vars(shapes))


def load_shapes(path):
    with np.load(path) as data:
        values = {name: data[name] for name in data.files}
    values["blind"] = int(values["blind"])
    return Shapes(**values)
