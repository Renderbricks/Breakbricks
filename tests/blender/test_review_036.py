"""What the review of 0.3.5 found (22.12.2026): data beside the file, obstacles, work by hand"""
import json
import os
import shutil

import bpy
import numpy as np
from test_review import add_mesh, ball, collection, copy_of, keyed, refused

from breakbricks.bl import bake, sample, scene, tools_ops


def prepare(case, zmbx):
    case.activate(case.empty)
    case.settings.zmbx_path = zmbx
    assert bpy.ops.breakbricks.prepare() == {"FINISHED"}


def stamp(path):
    return os.path.getmtime(os.path.join(path, "net.npz"))


# -- data beside the file ---------------------------------------------------------------------------------------------
def test_two_files_in_one_folder_keep_their_own_data(raw, zmbx):
    first = bpy.data.filepath
    second = os.path.join(raw.folder, "other.blend")
    shutil.copy(first, second)
    prepare(raw, zmbx)
    bpy.ops.wm.save_mainfile()
    mine, name = raw.files, raw.settings.folder
    before = stamp(mine)
    bpy.ops.wm.open_mainfile(filepath=second)
    other = type(raw)(raw.folder)
    prepare(other, zmbx)
    assert other.settings.folder.lower() != name.lower() and stamp(mine) == before


def test_prepare_in_a_saved_as_file_leaves_the_first_ones_data(case, zmbx):
    mine, before = case.files, stamp(case.files)
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(case.folder, "shot_v02.blend"))
    prepare(case, zmbx)
    assert case.files != mine and stamp(mine) == before


def test_prepare_twice_keeps_the_folder(case, zmbx):
    mine = case.files
    prepare(case, zmbx)
    assert case.files == mine
    case.settings.folder = ""                                   # as after undo
    prepare(case, zmbx)
    assert case.files == mine


def test_names_that_differ_only_in_case_are_one_folder(case):
    other = bpy.data.objects.new(case.settings.folder.swapcase(), None)
    bpy.context.scene.collection.objects.link(other)
    scene.name_folder(other)
    assert other.breakbricks.folder.lower() != case.settings.folder.lower()


def test_a_copy_with_a_shorter_name_is_still_the_copy(case):
    copy = copy_of(case)
    copy.name = "A"
    assert scene.original_of(copy) == case.empty and scene.original_of(case.empty) is None


# -- obstacles --------------------------------------------------------------------------------------------------------
def shape_of(ob):
    bpy.context.view_layer.update()
    return sample.mesh_shape(ob.evaluated_get(bpy.context.evaluated_depsgraph_get()), np.diag([1000.0, 1000, 1000, 1]),
                             np.array([0, 0, 500.0]))


def test_a_flat_obstacle_with_a_notch_keeps_it(case):
    notch = [(0, 0, 0), (2, 0, 0), (2, 2, 0), (1, 2, 0), (1, 1, 0), (0, 1, 0)]
    corner = add_mesh("Corner", notch, [tuple(range(6))], collection())
    assert shape_of(corner)[0] == "MESH"
    plain = add_mesh("Plain", [(0, 0, 0), (2, 0, 0), (2, 2, 0), (0, 2, 0)], [(0, 1, 2, 3)], collection())
    assert shape_of(plain)[0] == "HULL"


def test_a_round_floor_is_still_a_slab(case):
    bpy.ops.mesh.primitive_circle_add(vertices=500, radius=2, fill_type="NGON")
    assert shape_of(bpy.context.object)[0] == "HULL"


# -- by hand ----------------------------------------------------------------------------------------------------------
def test_a_part_moved_by_hand_outside_the_view_layer_is_refused(case):
    ob = case.parts[200]
    keyed(ob, (ob.location.copy(), ob.location + type(ob.location)((0, 0, 100))), (5, 50))
    aside = bpy.data.collections.new("Aside")
    bpy.context.scene.collection.children.link(aside)
    for home in list(ob.users_collection):
        home.objects.unlink(ob)
    aside.objects.link(ob)
    bpy.context.view_layer.layer_collection.children["Aside"].exclude = True
    ball(case)
    assert ob.name in refused(bpy.ops.breakbricks.preview)


def test_restore_with_locked_parts_unlocks_what_never_moved(case):
    ob = case.parts[10]
    ob[bake.LOCKED] = True
    assert bpy.ops.breakbricks.restore(hand=False) == {"FINISHED"} and ob.get(bake.LOCKED)
    assert bpy.ops.breakbricks.restore(hand=True) == {"FINISHED"} and bake.LOCKED not in ob


def test_unlock_says_which_keyframes_stay(case):
    ob = case.parts[10]
    keyed(ob, (ob.location.copy(), ob.location * 2), (5, 50))
    ob[bake.LOCKED] = True
    case.activate(ob)
    assert bpy.ops.breakbricks.unlock() == {"FINISHED"}
    assert bake.LOCKED not in ob and bake.is_hand(ob)           # the artist's own keys are never taken
    assert "yourself" in tools_ops.BREAKBRICKS_OT_unlock.__doc__


def test_prepare_says_how_many_parts_stand_elsewhere(case, zmbx):
    from breakbricks.bl import panel
    assert panel.moved_line({"moved": 0}) == ""
    ob = case.parts[10]
    ob.location.x += 100
    bpy.context.view_layer.update()
    prepare(case, zmbx)
    found = json.loads(case.settings.summary)
    assert found["moved"] == 1 and "1 part " in panel.moved_line(found)
