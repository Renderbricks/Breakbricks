"""Real models through the real importers. Local: needs the add-ons, the LDraw library and the model files of LDraw's
Official Model Repository; without them it is skipped."""
import json
import os
import sys

import bpy
import local
import numpy as np
import pytest

from breakbricks.bl import scene

SISTERS = os.path.join(local.MAIN, "..")
MODELS = os.path.join(SISTERS, "_LDRAW_", "omr", "models")
HOMES = {"renderdraw": os.path.join(SISTERS, "260917_Renderdraw", "addon"),
         "io_scene_importldraw": os.path.join(local.MAIN, "_CLAUDE_", "models", "addons")}


def imported(addon, name, folder, **more):
    """The Empty of a prepared model"""
    path = os.path.join(MODELS, name)
    for need in (path, os.path.join(HOMES[addon], addon), local.LDRAW):
        if not os.path.exists(need):
            pytest.skip(f"no {need}")
    sys.path.insert(0, HOMES[addon])
    module = __import__(addon)
    bpy.ops.wm.read_homefile(use_empty=True)
    bpy.context.scene.world = bpy.data.worlds.new("World")         # ImportLDraw colours it
    module.register()
    try:
        if addon == "renderdraw":
            bpy.ops.import_scene.renderdraw(filepath=path, ldraw_path=local.LDRAW)
        else:
            bpy.ops.import_scene.importldraw(filepath=path, ldrawPath=local.LDRAW, addEnvironment=False,
                                             positionCamera=False, **more)
    finally:
        module.unregister()
        sys.path.remove(HOMES[addon])
    bpy.ops.wm.save_as_mainfile(filepath=str(folder / "model.blend"))
    bpy.context.view_layer.objects.active = next(ob for ob in bpy.data.objects if scene.ldraw_name(ob))
    assert bpy.ops.breakbricks.prepare() == {"FINISHED"}
    return scene.active_model(bpy.context)


@pytest.mark.parametrize("addon, more, parts, connections", [
    ("renderdraw", {}, 61, 79), ("io_scene_importldraw", {"addGaps": False}, 62, 80),
    ("io_scene_importldraw", {"addGaps": True}, 62, 80)])
def test_the_jet_4918_through_both_importers(tmp_path, addon, more, parts, connections):
    empty = imported(addon, "100_4918-1_Jet.mpd", tmp_path, **more)
    found, p = json.loads(empty.breakbricks.summary), scene.load(empty)
    assert (found["parts"], found["with_data"], found["connections"], found["groups"]) == (parts, parts, connections, 1)
    assert p.info["ldu_from"] == "connections" and p.mm == pytest.approx(1000, rel=1e-4)


@pytest.mark.skipif(not os.environ.get("BREAKBRICKS_SLOW"), reason="set BREAKBRICKS_SLOW to run it")
def test_the_pet_shop_10218(tmp_path):
    empty = imported("renderdraw", "1320_10218-1.mpd", tmp_path)
    found, p = json.loads(empty.breakbricks.summary), scene.load(empty)
    assert (found["parts"], found["with_data"], found["connections"], found["groups"]) == (2044, 2042, 2770, 1)
    for number, ob in enumerate(p.objects):                 # every shape lies in the box of its object
        world = np.array([ob.matrix_world @ v for v in map(type(ob.location), ob.bound_box)]) * p.mm
        points = (np.concatenate(p.shapes.pieces(number)) + p.shapes.centre[number]) @ p.to_sim[:3, :3].T + p.to_sim[:3, 3]
        assert (points.min(0) > world.min(0) - 0.2).all() and (points.max(0) < world.max(0) + 0.2).all(), ob.name
