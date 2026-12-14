"""A .zmbx model as bodies: every part's vertices without studs in model space (mm, Y up), and from them the
collision shapes and the fastening of parts without a known connection."""
from dataclasses import dataclass

import numpy as np

from . import _vendor
from . import net as N
from . import poses as P
from . import shapes as S

DENSITY = 0.452e-3          # g per mm3 of hull: 2.18 g of a 2x4 brick over its 31.8 x 15.8 x 9.6 mm box
TOUCH_MM = 0.2              # parts this close touch
STUD_TOP = 1.92             # mm, stud and logo
STUD_RING = np.array([[2.4 * np.cos(a), STUD_TOP, 2.4 * np.sin(a)] for a in np.arange(8) * np.pi / 4])


@dataclass
class Model:
    scene: dict
    parts: dict             # the measured list
    table: dict             # the connection points
    names: list             # per part: its geometry file
    geometry: np.ndarray    # (n,) index into bodies
    bodies: list            # per geometry: (k, 3) vertices without studs in the part's own frame, mm
    wholes: list            # per geometry: the vertices with all studs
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
    points: np.ndarray      # (sum k, 3) float32: hull corners of all parts, model space mm, relative to the centre
    first: np.ndarray       # (n + 1,) where each part's corners start
    outer_points: np.ndarray    # the same of the whole part with its studs, not cut: what meets obstacles
    outer_first: np.ndarray
    centre: np.ndarray      # (n, 3) model space mm
    mass: np.ndarray        # (n,) g
    radius: np.ndarray      # (n,) mm: farthest corner from the centre
    box_min: np.ndarray     # (n, 3) model space mm, of the whole body
    box_max: np.ndarray
    left: int               # pairs that still overlap

    @property
    def n(self):
        return len(self.centre)

    def local(self, i):
        return self.points[self.first[i]:self.first[i + 1]]

    def points_of(self, i):
        return self.local(i) + self.centre[i]

    def outer(self, i):
        return self.outer_points[self.outer_first[i]:self.outer_first[i + 1]]

    def placed(self, to_sim):
        """The parts as the simulation wants them: ([engine.Shape], [whole part], rest poses (n, 7)). to_sim: (4, 4)
        rigid, model space -> sim space. At rest every part has the rotation zero: the corners themselves are
        turned."""
        turn = np.asarray(to_sim, float)[:3, :3]

        def split(points, first):
            points = points.astype(float) @ turn.T
            return [("HULL", points[a:b]) for a, b in zip(first[:-1], first[1:], strict=True)]
        rest = np.zeros((self.n, 7))
        rest[:, :3] = self.centre @ turn.T + np.asarray(to_sim, float)[:3, 3]
        rest[:, 3] = 1
        return split(self.points, self.first), split(self.outer_points, self.outer_first), rest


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
    names, geometry, bodies, wholes, faces, stands, seen = [], [], [], [], [], [], {}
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
            wholes.append(np.concatenate([vertices, *(STUD_RING @ turned.T + at for at, turned in knobs)]))
            faces.append((vertices, triangles(mesh)))
            stands.append(_one_per_place(logos + [(at, turned[:, 1]) for at, turned in knobs] + known))
        geometry.append(seen[key])
    return Model(scene, parts, table, names, np.array(geometry), bodies, wholes, faces, stands, matrix, placed, reason)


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
    """The collision shapes of a model. engine: the module with hull() and contacts()"""
    small = [engine.hull(S.shrink(engine.hull(body)[0]))[0] for body in model.bodies]
    large = [engine.hull(whole)[0] for whole in model.wholes]
    hulls, whole, low, high = [], [], np.empty((model.n, 3)), np.empty((model.n, 3))
    for i in range(model.n):
        m = model.matrix[i]
        hulls.append(small[model.geometry[i]] @ m[:3, :3].T + m[:3, 3])
        whole.append(large[model.geometry[i]] @ m[:3, :3].T + m[:3, 3])
        v = model.vertices(i)
        low[i], high[i] = v.min(0), v.max(0)
    hulls, _cuts, left = S.separate(hulls, engine.contacts, engine.hull, progress=progress)
    centre = np.array([h.mean(0) for h in hulls])
    local, outer = ([(h - c).astype(np.float32) for h, c in zip(some, centre, strict=True)]
                    for some in (hulls, whole))
    volume = np.array([engine.volume(body) for body in small])[model.geometry]
    return Shapes(np.concatenate(local), np.r_[0, np.cumsum([len(p) for p in local])],
                  np.concatenate(outer), np.r_[0, np.cumsum([len(p) for p in outer])], centre,
                  np.maximum(volume * DENSITY, 1e-3), np.array([np.linalg.norm(p, axis=1).max() for p in local]),
                  low, high, left)


def fasten_loose(model, net, engine):
    """The net with rows for what has no known connection: each loose group to the part it really touches; where
    nothing touches, to the nearest box - a part must not fall only because its connection is unknown."""
    group = N.components(net.n_parts, net.pairs)
    if group.max(initial=0) == 0:
        return net
    low, high = model.boxes()
    for reach in (0.1, 2.0, 20.0, 1e6):
        pairs, volume, centre = N.touching(low, high, reach)
        apart = group[pairs[:, 0]] != group[pairs[:, 1]]
        pairs, volume, centre = pairs[apart], volume[apart], centre[apart]
        if reach > 1 and len(pairs) > 200000:
            break
        planes, vertices = {}, {}
        for i in np.unique(pairs).tolist():
            vertices[i] = model.vertices(i)
            planes[i] = engine.hull(vertices[i])[1]
        score = S.touch_score(vertices, planes, pairs, TOUCH_MM)
        rows = N.fasten(net.n_parts, net.pairs, pairs, score * 1e9 + volume)
        net = N.with_fastened(net, pairs[rows], centre[rows])
        group = N.components(net.n_parts, net.pairs)
        if group.max() == 0:
            break
    return net


def save_shapes(shapes, path):
    with open(path, "wb") as handle:
        np.savez_compressed(handle, **vars(shapes))


def load_shapes(path):
    with np.load(path) as data:
        values = {name: data[name] for name in data.files}
    values["left"] = int(values["left"])
    return Shapes(**values)
