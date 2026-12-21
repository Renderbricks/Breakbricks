"""The wall of tests/wall.py as objects in Blender, saved in a folder, the way two kinds of importers leave a model."""
import os

import bpy
import numpy as np
import wall
from mathutils import Matrix

from breakbricks.bbcore import points

TABLE = points.load(os.path.join(os.path.dirname(points.__file__), "..", "data", "points.json.gz"))


def link(name, data, parent, world):
    """A new object at a place in the world, the way importers do it: no inverse of the parent"""
    ob = bpy.data.objects.new(name, data)
    bpy.context.scene.collection.objects.link(ob)
    ob.parent = parent
    ob.matrix_local = (parent.matrix_world.inverted() if parent else Matrix()) @ Matrix(world.tolist())
    bpy.context.view_layer.update()
    return ob


def build(style, folder, extras=True, joined=False):
    """The model's Empty. joined: the last two parts hang below the first and the second (ImportLDraw's minifigures)"""
    bpy.ops.wm.read_homefile(use_empty=True)
    stand = np.eye(4)
    if style == "name":                                 # its root stands the model up
        stand[:3, :3] = wall.STANDS
    above, meshes, made = {}, {}, []
    for k, name in enumerate(wall.CORNER if style == "ref" else wall.COURSE):
        place = stand.copy()
        place[:3, 3] = 0.01 * k, 0, 0.02 * k
        above[name] = link(name, None, above.get(wall.CORNER[k - 1]) if k else None, place)
    for number, (name, m, empties) in enumerate(wall.parts(style, extras), 1):
        if name not in meshes:
            vertices, faces = wall.mesh(name, TABLE)
            meshes[name] = bpy.data.meshes.new(name)
            meshes[name].from_pydata((vertices * wall.STYLES[style]).tolist(), [], faces.tolist())
        ob = link(f"{number:05}_{name}" if style == "name" else f"Brick {name[:4]}", meshes[name], above[empties[-1]],
                  wall.world_of(style, m, np.eye(4), 1.0))
        if style == "ref":
            ob["ld_ref"] = name
        else:
            ob.modifiers.new("Bevel", "BEVEL").width = 0.0002
            ob.modifiers.new("Edge Split", "EDGE_SPLIT")
        made.append(ob)
    if extras:
        cube = bpy.data.meshes.new("Cube")
        cube.from_pydata([(0, 0, 0), (0.01, 0, 0), (0, 0.01, 0)], [], [(0, 1, 2)])
        link("Cube", cube, above["wall.ldr"], np.eye(4))
    if joined:
        for child, parent in zip(made[-2:], made[:2], strict=True):
            world = child.matrix_world.copy()
            child.parent = parent
            child.matrix_world = world
    bpy.context.view_layer.update()
    os.makedirs(folder, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(folder, "wall.blend"))
    return above["wall.ldr"]
