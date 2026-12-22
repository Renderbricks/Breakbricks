"""The model in the Blender scene: its Empty, its parts, its folder, where everything stood before the break.

A part's number (bb_ordinal) is its row in the net and in every array of bbcore."""
import json
import os
import re
from dataclasses import dataclass

import bpy
import numpy as np
from mathutils import Matrix, Quaternion

from ..bbcore import ldraw
from ..bbcore import model as M
from ..bbcore import net as N
from ..bbcore.constants import FORMAT
from .job import UserError

PART_NAME = re.compile(r"^part(\.\d+)?$")           # the importer's names
RECORD, SOURCE = "mb_part_ordinal", "mb_part_source"    # the Renderbricks editor's record of a part; only read here
LD_REF, LD_PART = "ld_ref", "ld_part"      # Renderdraw: the part file of an object, and the record its editor keeps
ORDINAL, REST = "bb_ordinal", "bb_rest"


def is_model(ob):
    return ob.type == "EMPTY" and bool(ob.get("mb_import") or ob.breakbricks.folder or any(
        child.type == "MESH" and (RECORD in child or PART_NAME.match(child.name)) for child in ob.children[:3]))


def ldraw_name(ob):
    """The LDraw part file of an object, "" if it is none"""
    ref = ob.get(LD_REF)
    if not ref and isinstance(ob.get(LD_PART), str):        # a part placed in Renderdraw's editor has only its record
        try:
            ref = json.loads(ob[LD_PART]).get("file")
        except (ValueError, AttributeError):
            ref = None
    name = ldraw.part_name(ref, ob.name) if ob.type == "MESH" else ""
    return "" if name.startswith("stud") else name      # ImportLDraw can make an object of every stud


def model_of(ob):
    """The Empty of the model an object belongs to, or None. LDraw importers mark no Empty that all of them share, and
    a submodel is an Empty of its own: there the topmost one is the model"""
    way = []
    while ob is not None:
        way.append(ob)
        ob = ob.parent
    for one in way:                                     # asked first: below, every question walks through all objects
        if one.type == "EMPTY" and '"ldraw"' in one.breakbricks.summary:
            return one
    for one in way:
        if is_model(one):
            return one
    if not any(ldraw_name(one) for one in way) and not any(
            ldraw_name(child) for one in way[-1:] for child in one.children_recursive):
        return None
    others = set()                                      # Empties above a model that says it is one: a stage, no model
    for one in bpy.data.objects:
        if one.type == "EMPTY" and (one.breakbricks.folder or one.get("mb_import")):
            while one.parent is not None:
                one = one.parent
                others.add(one)
    ob, top = way[0], None
    for one in way:
        if one in others:
            break
        if one.type == "EMPTY":
            top = one
    if top is not None and (ldraw_name(ob) or any(ldraw_name(child) for child in top.children_recursive)):
        return top
    return None


def kind_of(empty):
    """"zmbx" or "ldraw". A prepared model says it itself"""
    if empty.breakbricks.summary:
        return json.loads(empty.breakbricks.summary).get("kind", "zmbx")
    if any(ob.type == "MESH" and (RECORD in ob or PART_NAME.match(ob.name)) for ob in empty.children):
        return "zmbx"
    return "ldraw" if any(ldraw_name(ob) for ob in empty.children_recursive) else "zmbx"


def below(empty):
    """The objects that can be parts of a model: of an LDraw model also those in its submodels"""
    return empty.children_recursive if kind_of(empty) == "ldraw" else empty.children


def belongs(ob, empty):
    """Whether an object is below a model as its parts are"""
    if kind_of(empty) != "ldraw":
        return ob.parent == empty
    while ob.parent is not None:
        ob = ob.parent
        if ob == empty:
            return True
    return False


def active_model(context):
    """The model the panel works on: the active object's; with a control object or an obstacle active the one it works
    on; else the one other selected objects belong to, or the only prepared model of the scene"""
    active = context.active_object
    found = model_of(active) if active else None
    if found is None:
        prepared = [ob for ob in context.scene.objects if ob.type == "EMPTY" and ob.breakbricks.folder]
        if len(prepared) == 1:
            return prepared[0]
        selected = {model_of(ob) for ob in context.selected_objects} - {None}
        if len(selected) == 1:
            return selected.pop()
        mine = [ob for ob in prepared if active is not None and any(
            entry is not None and active.name in entry.all_objects
            for entry in (ob.breakbricks.controls, *(c.collection for c in ob.breakbricks.colliders)))]
        found = mine[0] if len(mine) == 1 else None
    return found


def why_not(context):
    """Lines for the user: why active_model finds nothing"""
    ob = context.active_object
    if ob is not None and ldraw_name(ob):
        return ["These parts belong to no Empty", "Parent them to one Empty: it is the model"]
    while ob is not None and ob.parent is not None:
        ob = ob.parent
    if ob is not None and any(modifier.type == "NODES" and not len(one.data.polygons)
                              for one in (ob, *ob.children) if one.type == "MESH" for modifier in one.modifiers):
        return ["This model is made of Geometry Nodes instances", "Import it with one object per part"]
    return ["Select a part of a Mecabricks or LDraw model"]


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


def ldraw_parts(empty):
    """(objects, their part files, number of meshes left out), by object name. Left out: no part number or no mesh. What
    hangs below a part goes with it and is not counted"""
    meshes = sorted((ob for ob in empty.children_recursive if ob.type == "MESH"), key=lambda ob: ob.name)
    parts = [(ob, name) for ob in meshes if len(ob.data.polygons) for name in [ldraw_name(ob)] if name]
    mine = {ob for ob, _ in parts}
    left_out = sum(ob not in mine and ob.parent not in mine for ob in meshes)
    return [ob for ob, _ in parts], [name for _, name in parts], left_out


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


def owner_of(name):
    """(.blend, Empty) that a folder beside the file was last prepared for, by name; ("", "") if an older Breakbricks
    did not note it, None if there is no prepared data"""
    path = os.path.normpath(bpy.path.abspath("//breakbricks/" + name))
    try:
        with open(os.path.join(path, "model.json"), encoding="utf-8") as handle:
            return tuple(json.load(handle).get("owner", ("", "")))
    except (OSError, ValueError):
        return None


def name_folder(empty):
    """Give a model a folder name that no other model of this file uses, nor one of another .blend beside it. Windows
    and macOS do not tell large from small letters in it"""
    others = [ob for ob in bpy.data.objects if ob != empty and ob.type == "EMPTY"]
    taken = {ob.breakbricks.folder.lower() for ob in others}
    had = empty.breakbricks.folder

    def free(name):
        if name.lower() in taken:
            return False
        owner = owner_of(name)
        if owner is None or owner[0] == os.path.basename(bpy.data.filepath):
            return True
        return not owner[0] and name == had         # noted by nobody: ours if the model says so
    name = had or bpy.path.clean_name(empty.name)
    base, k = name, 1
    while not free(name):
        k += 1
        name = f"{base}_{k}"
    empty.breakbricks.folder = name


def original_of(empty):
    """The model a copy shares its folder with, or None. Prepare noted whose data it is; if that name is gone, the
    shortest one counts: Blender numbers copies"""
    same = [ob for ob in bpy.data.objects if ob.type == "EMPTY" and ob.breakbricks.folder == empty.breakbricks.folder]
    if len(same) < 2:
        return None
    noted = (owner_of(empty.breakbricks.folder) or ("", ""))[1]
    first = min(same, key=lambda ob: (ob.name != noted, len(ob.name), ob.name))
    return first if first != empty else None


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
    original = original_of(empty)
    if original is not None:
        raise UserError(f"{empty.name} is a copy of {original.name}: press Prepare once, so that it gets its own data")
    try:
        with open(os.path.join(folder, "model.json"), encoding="utf-8") as handle:
            info = json.load(handle)
        if info.get("format") != FORMAT:
            raise UserError("This model was prepared by an older Breakbricks: press Prepare")
        net, shapes = N.load(os.path.join(folder, "net.npz")), M.load_shapes(os.path.join(folder, "shapes.npz"))
        with np.load(os.path.join(folder, "request.npz")) as data:
            local, then = data["local"], data["empty"]
    except (OSError, KeyError, ValueError) as error:
        raise UserError("The prepared data is missing: run Prepare") from error
    objects = [None] * net.n_parts
    for ob in below(empty):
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
    moved, stood = 0, local.copy()
    for number, own in enumerate(rests(objects, empty, stood)):
        apart, long = np.abs(own - stood[number]), np.linalg.norm(stood[number, :3, :3], axis=0).max()
        if apart[:3, 3].max() * size.max() * info["mm_per_unit"] > 0.5 or apart[:3, :3].max() > 0.02 * long:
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
                    "delta_quaternion": list(ob.delta_rotation_quaternion),
                    "matrix": [value for row in ob.matrix_basis for value in row]}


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
    """The unbroken part's transform below its parent"""
    own = ob.matrix_basis if REST not in ob else Matrix(np.reshape(ob[REST]["matrix"], (4, 4)).tolist())
    return ob.matrix_parent_inverse @ own


def above(ob, empty):
    """Where the unbroken parent of a part is below the model's Empty; None if that is its parent. An LDraw part can hang
    below a submodel's Empty, and below another part: ImportLDraw joins the parts of a minifigure so"""
    return None if ob.parent == empty else rest_below(ob.parent, empty)


def rests(objects, empty, stood):
    """Per part its unbroken transform below the model's Empty, (4, 4). An animated part is asked for it only if
    Breakbricks knows it: else it is where it stood at Prepare (stood), and what hangs below it is measured from there"""
    numbers, out = {ob: number for number, ob in enumerate(objects)}, [None] * len(objects)

    def rest(number):
        ob = objects[number]
        if out[number] is None:
            if animated(ob) and REST not in ob:
                out[number] = stood[number]
                return out[number]
            own, one = np.array(rest_local(ob)), ob.parent
            while one != empty and one not in numbers:
                own, one = np.array(rest_local(one)) @ own, one.parent
            out[number] = own if one == empty else rest(numbers[one]) @ own
        return out[number]
    return [rest(number) for number in range(len(objects))]


def rest_below(ob, empty):
    """The unbroken part's transform below the model's Empty"""
    way = above(ob, empty)
    return rest_local(ob) if way is None else way @ rest_local(ob)
