"""A small LDraw wall made by code, the way two kinds of importers leave a model in the scene. No part file is needed: a
part is a box of its nominal size with a cylinder on every stud the shipped table names.

ref:  mesh in millimetres, objects scaled 0.001, the part file in the property ld_ref (as Renderdraw does it)
name: mesh in metres, objects not scaled, the part file only in the object's name (as ImportLDraw does it)"""
import numpy as np

SIZE = {"3001.dat": (80, 24, 40), "3003.dat": (40, 24, 40), "3020.dat": (80, 8, 40), "plate": (960, 8, 960)}       # LDU: width, height, depth
OTHER = (40, 24, 40)
STANDS = np.array([[1, 0, 0], [0, 0, 1], [0, -1, 0]], float)        # LDraw's y down -> Blender's z up
LDU = 0.0004                                                        # metres
STYLES = {"ref": 0.4, "name": LDU}                                  # mesh units per LDU
COURSE, CORNER = ("wall.ldr", "course.ldr"), ("wall.ldr", "course.ldr", "corner.ldr")


def at(x, y, stretch=(1, 1, 1)):
    m = np.diag([*stretch, 1.0])
    m[:2, 3] = x, y
    return m


def parts(style="ref", extras=True):
    """[(part file, LDraw matrix in LDU, names of the Empties above it)]"""
    top = ("wall.ldr",)
    corner = CORNER if style == "ref" else COURSE
    out = [("3001.dat", at(-40, 0), top), ("3001.dat", at(40, 0), top), ("3001.dat", at(0, -24), COURSE),
           ("3003.dat", at(-60, -24), corner), ("3003.dat", at(60, -24), COURSE), ("3001.dat", at(-40, -48), top),
           ("3001.dat", at(40, -48), top)]
    if extras:
        out += [("3001.dat", at(-40, -72, (-1, 1, 1)), top), ("3003.dat", at(60, -96, (1, 2, 1)), top),
                ("wall - custom.dat", at(20, -72), top)]
        if style == "ref":
            out.append(("wall - hose.ldr", at(-40, -96), top))
    return out


def studs(name, table):
    return [p for p in table.get(name, ()) if p.connector[:2] == ("SNAP_CYL", "M") and abs(p.length - 4) < 0.6
            and {radius for _, radius in p.connector[2]} == {6.0}]


def mesh(name, table, stud_height=4.0, sides=16):
    """(vertices in LDU, triangles)"""
    w, h, d = SIZE.get(name, OTHER)
    points = [np.array([[x, y, z] for x in (-w / 2, w / 2) for y in (0, h) for z in (-d / 2, d / 2)], float)]
    faces = [np.array([[0, 1, 3], [0, 3, 2], [4, 6, 7], [4, 7, 5], [0, 4, 5], [0, 5, 1], [2, 3, 7], [2, 7, 6], [0, 2, 6],
                       [0, 6, 4], [1, 5, 7], [1, 7, 3]])]
    turn = np.arange(sides) * 2 * np.pi / sides
    k, after = np.arange(sides), (np.arange(sides) + 1) % sides
    wheel = np.concatenate([np.stack([k, after, after + sides], 1), np.stack([k, after + sides, k + sides], 1),
                            np.stack([np.full(sides, 2 * sides), k + sides, after + sides], 1)])
    first = 8
    for p in studs(name, table):
        x, y, z = p.start
        foot = np.stack([x + 6 * np.cos(turn), np.full(sides, float(y)), z + 6 * np.sin(turn)], 1)
        points += [foot, foot - [0, stud_height, 0], [[x, y - stud_height, z]]]
        faces.append(wheel + first)
        first += 2 * sides + 1
    return np.concatenate(points), np.concatenate(faces)


def world_of(style, matrix, place, scale):
    """Where an object of this style has a part with this LDraw matrix"""
    out = np.eye(4)
    out[:3, :3] = STANDS @ matrix[:3, :3] * (LDU / STYLES[style])
    out[:3, 3] = STANDS @ matrix[:3, 3] * LDU
    return place @ np.diag([scale, scale, scale, 1.0]) @ out


def request(style, table, place=None, scale=1.0, extras=True, shrink=(1, 1, 1), stud_height=4.0, only=None):
    """What ldraw.save_request takes, by name"""
    place = np.eye(4) if place is None else place
    rows = parts(style, extras) if only is None else only
    kinds, geometry, meshes = {}, [], []
    for name, _, _ in rows:
        if name not in kinds:
            kinds[name] = len(kinds)
            vertices, triangles = mesh(name, table, stud_height)
            meshes.append((vertices * STYLES[style] * shrink, triangles))
        geometry.append(kinds[name])
    return {"names": [name for name, _, _ in rows], "root": place @ np.diag([scale, scale, scale, 1.0]),
            "world": np.array([world_of(style, m, place, scale) for _, m, _ in rows]), "geometry": geometry,
            "meshes": meshes}
