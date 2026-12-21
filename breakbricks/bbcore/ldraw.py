"""An LDraw model as it stands in the scene: which part every object is, where it is, its mesh. Start reading at read().

No model file and no LDraw library is needed: the number of a part leads to its connection points (points.py), its
mesh gives the shapes. The mesh of a part is in the part's own LDraw frame (y down), whatever importer made it; only
the unit differs."""
import re
from dataclasses import dataclass

import numpy as np

from . import model as M
from . import net as N

IN_NAME = re.compile(r"^(?:\d+_)?(.+?\.dat)(?:\.\d{3,})?$", re.IGNORECASE)      # 00012_3001.dat, 3001.dat.001
REAL_LDU = 0.0004                                   # world units: an LDU is 0.4 mm, Blender's unit a metre
TURN = np.array([[1, 0, 0], [0, 0, -1], [0, 1, 0]], float)                      # model space, Y up -> world, Z up
NO_POINTS = 3                                       # net.Net.reason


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
    ldu_from: str               # what told the size of an LDU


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


def read(request, table):
    """The model in its own space (mm, Y up, origin at its Empty) and the way back to the world. table: points.load"""
    n = len(request.names)
    size = np.linalg.norm(request.world[:, :3, :3], axis=1).mean(1)             # of the objects, per part
    ldu, ldu_from = REAL_LDU, "real size"
    mm = 0.4 / ldu
    origin = request.root[:3, 3]
    matrix = np.tile(np.eye(4), (n, 1, 1))
    matrix[:, :3, :3] = TURN.T @ (request.world[:, :3, :3] / size[:, None, None])
    matrix[:, :3, 3] = (request.world[:, :3, 3] - origin) @ TURN * mm
    placed, reason = _placed(request.names, matrix, table)
    bodies, faces, stands = [], [], []
    for g in range(len(request.vertex_first) - 1):
        one = int(np.flatnonzero(request.geometry == g)[0])
        vertices, triangles = request.mesh(g)
        vertices *= mm * size[one]
        studs = M._one_per_place([(0.4 * np.array(p.start), M._unit(np.array(p.axis))) for p in table.get(
            request.names[one], ()) if is_stud(p)])
        bodies.append(M.S.strip_studs(vertices, [(s[:3], s[3:]) for s in studs]))
        faces.append((vertices, triangles))
        stands.append(studs)
    model = M.Model({}, {}, table, request.names, request.geometry, bodies, faces, stands, matrix, placed, reason)
    to_world = np.eye(4)
    to_world[:3, :3], to_world[:3, 3] = TURN / mm, origin
    return Read(model, to_world, mm, ldu_from)


def is_stud(point):
    """A stud, by its shape: a round male end 6 LDU thick and 4 high (model.read asks the same)"""
    kind, gender, shapes, _ = point.connector
    return kind == "SNAP_CYL" and gender == "M" and abs(point.length - 4) < 0.6 and {s[1] for s in shapes} == {6.0}


def _placed(names, matrix, table):
    """net.placed_points for parts that are LDraw parts already"""
    reason = np.zeros(len(names), np.uint8)
    owner, start, axis, length, connector, kind = [], [], [], [], [], []
    flip = np.sign(N.LDU_TO_MM)
    for i, name in enumerate(names):
        found = table.get(name)
        if not found:
            reason[i] = NO_POINTS
            continue
        turn = matrix[i, :3, :3]
        for p in found:
            owner.append(i)
            start.append((turn @ (0.4 * np.array(p.start)) + matrix[i, :3, 3]) / N.LDU_TO_MM)
            axis.append(turn @ np.array(p.axis) * flip)
            length.append(p.length)
            connector.append(p.connector)
            kind.append(p.kind)
    return (np.array(owner, np.int64), np.array(start, float).reshape(-1, 3), np.array(axis, float).reshape(-1, 3),
            np.array(length, float), connector, kind), reason
