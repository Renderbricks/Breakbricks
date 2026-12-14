"""The model in the Blender scene: its Empty, its parts, its folder, where everything stood before the break.

A part's number (bb_ordinal) is its row in the net and in every array of bbcore."""
import json
import os
import re
from dataclasses import dataclass

import bpy
import numpy as np
from mathutils import Matrix, Quaternion

from ..bbcore import model as M
from ..bbcore import net as N
from .job import UserError

PART_NAME = re.compile(r"^part(\.\d+)?$")           # the importer's names
RECORD, SOURCE = "mb_part_ordinal", "mb_part_source"    # the Renderbricks editor's record of a part; only read here
ORDINAL, REST = "bb_ordinal", "bb_rest"


def is_model(ob):
    return ob.type == "EMPTY" and bool(ob.get("mb_import") or ob.breakbricks.folder or any(
        child.type == "MESH" and (RECORD in child or PART_NAME.match(child.name)) for child in ob.children[:3]))


def model_of(ob):
    """The Empty of the model an object belongs to, or None"""
    while ob is not None:
        if is_model(ob):
            return ob
        ob = ob.parent
    return None


def active_model(context):
    """The model the panel works on: the active object's; with a control object or anything else active, the only
    prepared model of the scene"""
    found = model_of(context.active_object) if context.active_object else None
    if found is None:
        prepared = [ob for ob in context.scene.objects if ob.type == "EMPTY" and ob.breakbricks.folder]
        mine = [ob for ob in prepared if context.active_object is not None and ob.breakbricks.controls is not None
                and context.active_object.name in ob.breakbricks.controls.objects]
        found = mine[0] if mine else prepared[0] if len(prepared) == 1 else None
    return found


def find_parts(empty):
    """(objects, their place in the .zmbx, by_name). With the editor's record its numbers count - parts may then have
    been deleted, duplicated or renamed -, without it the importer's names part, part.001, ... in file order."""
    meshes = [ob for ob in empty.children if ob.type == "MESH"]
    with_record = [ob for ob in meshes if RECORD in ob]
    if with_record:
        sources = [str(ob.get(SOURCE, "0")) for ob in with_record]
        main = max(sorted(set(sources)), key=sources.count)
        parts = [ob for ob, source in zip(with_record, sources, strict=True) if source == main]
        parts.sort(key=lambda ob: (int(ob[RECORD]), ob.name))
        return parts, [int(ob[RECORD]) for ob in parts], False
    parts = [ob for ob in meshes if PART_NAME.match(ob.name)]
    parts.sort(key=lambda ob: int(ob.name[5:] or 0))
    return parts, list(range(len(parts))), True


# -- files --------------------------------------------------------------------------------------------------------
def folder_of(empty, create=False):
    """Absolute path of the model's folder beside the .blend"""
    if not bpy.data.filepath:
        raise UserError("Save the .blend file first: Breakbricks keeps its data beside it")
    if not empty.breakbricks.folder:
        raise UserError("Prepare the model first")
    path = os.path.normpath(bpy.path.abspath("//breakbricks/" + empty.breakbricks.folder))
    if create:
        os.makedirs(path, exist_ok=True)
    return path


def name_folder(empty):
    """Give a model a folder name that no other model of the file uses"""
    taken = {ob.breakbricks.folder for ob in bpy.data.objects if ob != empty and ob.type == "EMPTY"}
    name = empty.breakbricks.folder or bpy.path.clean_name(empty.name)
    base, k = name, 1
    while name in taken:
        k += 1
        name = f"{base}_{k}"
    empty.breakbricks.folder = name


@dataclass
class Prepared:
    """What Prepare left on the disk, and the objects it belongs to"""
    empty: bpy.types.Object
    folder: str
    info: dict                      # model.json
    net: N.Net
    shapes: M.Shapes
    objects: list                   # by part number; None: the object is gone
    empty_world: np.ndarray         # (4, 4)
    rest_world: np.ndarray          # (n, 4, 4) where the parts stand unbroken
    to_sim: np.ndarray              # (4, 4) rigid: model space mm -> sim space mm

    @property
    def mm(self):
        return self.info["mm_per_unit"]


def load(empty):
    """Prepared, or UserError with what to do"""
    folder = folder_of(empty)
    try:
        with open(os.path.join(folder, "model.json"), encoding="utf-8") as handle:
            info = json.load(handle)
        net, shapes = N.load(os.path.join(folder, "net.npz")), M.load_shapes(os.path.join(folder, "shapes.npz"))
        with np.load(os.path.join(folder, "request.npz")) as data:
            local, then = data["local"], data["empty"]
    except (OSError, KeyError, ValueError) as error:
        raise UserError("The prepared data is missing: run Prepare") from error
    objects = [None] * net.n_parts
    for ob in empty.children:
        number = ob.get(ORDINAL)
        if number is not None and 0 <= number < net.n_parts and objects[number] is None:
            objects[number] = ob
    gone = sum(ob is None for ob in objects)
    if gone:
        raise UserError(f"{gone} parts were deleted since Prepare: run Prepare again")
    now = np.array(empty.matrix_world)
    size = np.linalg.norm(now[:3, :3], axis=0)
    if np.abs(size - np.linalg.norm(then[:3, :3], axis=0)).max() > 1e-4 * size.max():
        raise UserError("The model was scaled since Prepare: run Prepare again")
    # an animated part is asked for its rest only if Breakbricks knows it
    moved = 0
    for number, ob in enumerate(objects):
        if REST in ob or not animated(ob):
            own = np.array(rest_local(ob))
            apart = np.abs(own - local[number])
            if apart[:3, 3].max() * size.max() * info["mm_per_unit"] > 0.5 or apart[:3, :3].max() > 0.02:
                moved += 1
            local[number] = own
    if moved:
        raise UserError(f"{moved} parts were moved since Prepare: run Prepare again")
    to_world = now @ np.linalg.solve(then, np.array(info["model_to_world"]))
    to_sim = to_world * info["mm_per_unit"]
    to_sim[3] = 0, 0, 0, 1
    return Prepared(empty, folder, info, net, shapes, objects, now, now @ local, to_sim)


# -- transforms ---------------------------------------------------------------------------------------------------
def animated(ob):
    data = ob.animation_data
    return data is not None and bool(data.action or data.drivers or data.nla_tracks)


def remember_rest(ob):
    """Keep a part's own transform, once, before the first key is written"""
    if REST not in ob:
        ob[REST] = {"mode": ob.rotation_mode, "location": list(ob.location), "euler": list(ob.rotation_euler),
                    "quaternion": list(ob.rotation_quaternion), "axis": list(ob.rotation_axis_angle),
                    "delta_quaternion": list(ob.delta_rotation_quaternion)}


def put_to_rest(ob):
    """A part's transform as remembered"""
    rest = ob[REST]
    ob.rotation_mode = rest["mode"]
    ob.location, ob.rotation_euler, ob.rotation_quaternion, ob.rotation_axis_angle, ob.delta_rotation_quaternion = (
        list(rest[name]) for name in ("location", "euler", "quaternion", "axis", "delta_quaternion"))


def delta_rotation(ob, mode):
    """The part's extra rotation (delta transform) as a quaternion, for the rotation mode its values belong to"""
    if mode == "QUATERNION":
        return Quaternion(ob[REST]["delta_quaternion"] if REST in ob else ob.delta_rotation_quaternion).normalized()
    if mode == "AXIS_ANGLE":
        angle, *axis = ob.delta_rotation_axis_angle
        return Quaternion(axis, angle)
    euler = ob.delta_rotation_euler.copy()
    euler.order = mode
    return euler.to_quaternion()


def rest_local(ob):
    """The unbroken part's transform below its Empty"""
    if REST not in ob:
        return ob.matrix_parent_inverse @ ob.matrix_basis
    rest = ob[REST]
    mode = rest["mode"]
    if mode == "QUATERNION":
        own = Quaternion(rest["quaternion"]).normalized()
    elif mode == "AXIS_ANGLE":
        angle, *axis = rest["axis"]
        own = Quaternion(axis, angle)
    else:
        from mathutils import Euler
        own = Euler(rest["euler"], mode).to_quaternion()
    size = [a * b for a, b in zip(ob.scale, ob.delta_scale, strict=True)]
    place = [a + b for a, b in zip(rest["location"], ob.delta_location, strict=True)]
    return ob.matrix_parent_inverse @ Matrix.LocRotScale(place, delta_rotation(ob, mode) @ own, size)
