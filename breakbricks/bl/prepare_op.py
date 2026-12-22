"""Prepare: hand the model to bbcore.prepare and number its parts."""
import hashlib
import json
import os

import bpy
import numpy as np

from ..bbcore import ldraw
from ..bbcore import prepare as core
from . import job, scene


def translate(pairs_json, new_number):
    """Hand-made entries [[i, j, ...], ...] after the parts got other numbers; entries of deleted parts go"""
    entries = json.loads(pairs_json) if pairs_json else []
    return json.dumps([[new_number[e[0]], new_number[e[1]], *e[2:]] for e in entries
                       if e[0] in new_number and e[1] in new_number])


def model_file(settings):
    """The .zmbx file as a full path. Save As into another folder leaves a relative path pointing nowhere (Blender turns
    only its own paths): then the place where the last Prepare found the file counts, unless the path was changed."""
    path = os.path.abspath(bpy.path.abspath(settings.zmbx_path))
    if not os.path.isfile(path) and settings.zmbx_found:
        stored, found = json.loads(settings.zmbx_found)
        if stored == settings.zmbx_path:
            return found if os.path.isfile(found) else path
    return path


def read_zmbx(empty):
    """(objects, meshes left out, what writes the request file, path of the .zmbx)"""
    settings = empty.breakbricks
    path = model_file(settings)
    if not settings.zmbx_path or not os.path.isfile(path):
        raise job.UserError(f"Name the .zmbx file of the model. There is no file {path if settings.zmbx_path else ''}")
    objects, ordinal, by_name = scene.find_parts(empty)
    if not objects:
        raise job.UserError(f"{empty.name} has no parts of a Mecabricks import")

    def save(file, world, _root):
        core.save_request(file, path, world, ordinal, by_name)
    return objects, sum(ob.type == "MESH" for ob in empty.children) - len(objects), save, path


def read_ldraw(empty):
    """Generator (job.py) that returns what read_zmbx does; there is no file, the meshes in the scene are the model.
    A part that comes in several colours has several meshes: one of them is enough"""
    objects, names, left_out = scene.ldraw_parts(empty)
    if not objects:
        raise job.UserError(f"{empty.name} has no parts of an LDraw import")
    known, numbers, meshes, geometry = {}, {}, [], []
    for at, (ob, name) in enumerate(zip(objects, names, strict=True)):
        if (ob.data, name) not in known:
            corners = corners_of(ob.data)
            key = name, *(hashlib.sha1(values.tobytes()).digest() for values in corners)
            if key not in numbers:
                numbers[key] = len(meshes)
                meshes.append(corners)
            known[ob.data, name] = numbers[key]
            if len(known) % 20 == 0:
                yield "Reading the parts", at, len(objects)
        geometry.append(known[ob.data, name])

    def save(file, world, root):
        ldraw.save_request(file, names, world, root, geometry, meshes)
    return objects, left_out, save, None


def corners_of(mesh):
    """(vertices (k, 3), triangles (t, 3)) of a mesh, without its object's modifiers"""
    mesh.calc_loop_triangles()
    vertices = np.empty(3 * len(mesh.vertices), np.float32)
    mesh.vertices.foreach_get("co", vertices)
    triangles = np.empty(3 * len(mesh.loop_triangles), np.int32)
    mesh.loop_triangles.foreach_get("vertices", triangles)
    return vertices.reshape(-1, 3), triangles.reshape(-1, 3)


def work(context, empty):
    """Generator (job.py)"""
    settings = empty.breakbricks
    if not bpy.data.filepath:
        raise job.UserError("Save the .blend file first: Breakbricks keeps its data beside it")
    kind = scene.kind_of(empty)
    objects, left_out, save, path = (yield from read_ldraw(empty)) if kind == "ldraw" else read_zmbx(empty)
    before = settings.folder
    scene.name_folder(empty)
    folder = scene.folder_of(empty, create=True)
    local = np.array([scene.rest_below(ob, empty) for ob in objects]).reshape(-1, 4, 4)
    world = np.array(empty.matrix_world)
    try:
        # into files of their own first: an earlier Prepare stays valid until this one is complete
        fresh = os.path.join(folder, "new")
        os.makedirs(fresh, exist_ok=True)
        save(os.path.join(fresh, "request.npz"), world @ local, world)
        yield from job.child("prepare", ["request.npz", "."], fresh)
    except BaseException:
        settings.folder = before
        raise
    with open(os.path.join(fresh, "model.json"), encoding="utf-8") as handle:
        info = json.load(handle)
    info["owner"] = os.path.basename(bpy.data.filepath), empty.name
    with open(os.path.join(fresh, "model.json"), "w", encoding="utf-8") as handle:
        json.dump(info, handle)
    np.savez(os.path.join(fresh, "request.npz"), local=local, empty=world)
    for name in ("net.npz", "shapes.npz", "request.npz", "model.json"):
        os.replace(os.path.join(fresh, name), os.path.join(folder, name))
    for name in ("job.npz", "raw.npz", "raw.json", "plan.npz"):         # belongs to the old numbers
        if os.path.exists(os.path.join(folder, name)):
            os.remove(os.path.join(folder, name))
    new_number = {}
    for number, ob in enumerate(objects):
        if scene.ORDINAL in ob:
            new_number.setdefault(int(ob[scene.ORDINAL]), number)
    for name in ("bb_break", "bb_fastened"):
        if empty.get(name):
            empty[name] = translate(empty[name], new_number)
    for ob in scene.below(empty):
        if scene.ORDINAL in ob:
            del ob[scene.ORDINAL]
    for number, ob in enumerate(objects):
        ob[scene.ORDINAL] = number
    if path is not None:
        settings.zmbx_path = bpy.path.relpath(path) if _same_drive(path) else path
        settings.zmbx_found = json.dumps([settings.zmbx_path, path])
    same = ("format", "kind", "parts", "with_data", "fastened", "connections", "groups", "mm_per_unit")
    settings.summary = json.dumps({**{name: info[name] for name in same}, "loose": len(info["loose"]),
                                   "moved": len(info["moved"]), "left_out": left_out})
    settings.preview = settings.result = ""


def _same_drive(path):
    return os.path.splitdrive(path)[0].lower() == os.path.splitdrive(bpy.data.filepath)[0].lower()


class BREAKBRICKS_OT_prepare(job.JobOperator, bpy.types.Operator):
    """Find the connections of the model and build its collision shapes. Needed once, and again after parts were
    moved, added or deleted"""
    bl_idname = "breakbricks.prepare"
    bl_label = "Prepare"
    bl_options = {"REGISTER", "UNDO"}
    title = "Prepare"

    @classmethod
    def allowed(cls, context):
        if scene.active_model(context) is None:
            cls.poll_message_set(". ".join(scene.why_not(context)))
            return False
        return True

    def work(self, context):
        empty = scene.active_model(context)
        yield from work(context, empty)
        found = json.loads(empty.breakbricks.summary)
        self.report({"INFO"}, f"{found['parts']} parts, {found['connections']} connections, "
                              f"{found['fastened']} fastened by touch")


CLASSES = (BREAKBRICKS_OT_prepare,)
