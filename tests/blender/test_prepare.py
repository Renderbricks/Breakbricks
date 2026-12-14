import json
import os
import shutil

import bpy
import local
import numpy as np
import pytest
from mathutils import Matrix

from breakbricks.bl import job, scene


def prepare(case, path):
    """Runs Prepare; the text of the error, or None"""
    case.settings.zmbx_path = path
    return refused(bpy.ops.breakbricks.prepare)


def refused(operator, **more):
    """Calls an operator; the text of its error, or None. In background a report of type ERROR is raised"""
    try:
        operator(**more)
    except RuntimeError as error:
        return str(error)
    return None


def summary(case):
    return json.loads(case.settings.summary)


def test_prepare_counts(case):
    found = summary(case)
    assert (found["parts"], found["with_data"], found["loose"], found["fastened"], found["groups"]) == (254, 253, 4, 4, 1)
    assert found["moved"] == found["left_out"] == 0


def test_every_part_has_its_ordinal(case):
    assert [ob["bb_ordinal"] for ob in case.parts] == list(range(254))


def test_model_space_puts_shapes_on_the_objects(case):
    p = scene.load(case.empty)
    assert p.mm == pytest.approx(1000, rel=1e-4)
    for number in (0, 50, 120, 253):
        ob = p.objects[number]
        world = np.array([ob.matrix_world @ v.co for v in ob.data.vertices]) * p.mm
        points = (np.concatenate(p.shapes.pieces(number)) + p.shapes.centre[number]) @ p.to_sim[:3, :3].T + p.to_sim[:3, 3]
        assert (points.min(0) > world.min(0) - 0.1).all() and (points.max(0) < world.max(0) + 0.1).all()


def test_data_of_an_older_version_asks_for_prepare(case):
    path = os.path.join(case.files, "model.json")
    with open(path, encoding="utf-8") as handle:
        info = json.load(handle)
    del info["format"]
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(info, handle)
    assert "older Breakbricks: press Prepare" in refused(bpy.ops.breakbricks.preview)
    assert bpy.ops.breakbricks.restore() == {"FINISHED"}


def test_moved_rotated_scaled_model_gives_the_same_net(raw, zmbx, case, prepared_file):
    before = scene.load(case.empty).net
    case.empty.matrix_world = (Matrix.Translation((1, 2, 3)) @ Matrix.Rotation(np.radians(30), 4, "Z")
                               @ Matrix.Scale(2.5, 4) @ case.empty.matrix_world)
    bpy.context.view_layer.update()
    assert "scaled" in refused(bpy.ops.breakbricks.preview)
    assert prepare(case, zmbx) is None
    after = scene.load(case.empty)
    assert (after.net.pairs == before.pairs).all() and after.mm == pytest.approx(400, rel=1e-4)
    assert np.allclose(after.to_sim[:3, 3], np.array(case.empty.matrix_world)[:3, 3] * after.mm, atol=0.5)


def test_moving_the_prepared_model_needs_no_new_prepare(case):
    case.empty.matrix_world = Matrix.Translation((1, 0, 0)) @ Matrix.Rotation(1, 4, "Z") @ case.empty.matrix_world
    bpy.context.view_layer.update()
    p = scene.load(case.empty)
    ob = p.objects[50]
    middle = np.mean([ob.matrix_world @ v.co for v in ob.data.vertices], axis=0) * p.mm
    at = p.shapes.centre[50] @ p.to_sim[:3, :3].T + p.to_sim[:3, 3]
    assert np.linalg.norm(middle - at) < 20


def test_non_uniform_scale_is_refused(raw, zmbx):
    raw.empty.scale.z *= 2
    bpy.context.view_layer.update()
    assert "scale" in prepare(raw, zmbx)


def test_one_moved_part_counts_where_it_stands(case, zmbx):
    part = case.parts[7]
    part.location.x += 30                       # mm below the Empty
    bpy.context.view_layer.update()
    assert "moved" in refused(bpy.ops.breakbricks.preview)
    assert prepare(case, zmbx) is None and summary(case)["moved"] == 1
    assert scene.load(case.empty).info["moved"] == [7]


def test_wrong_file_is_refused(raw):
    path = None
    for folder, _, files in os.walk(local.MODELS):
        path = path or next((os.path.join(folder, f) for f in files if f.endswith(".zmbx") and "Galaxy" not in f), None)
    message = prepare(raw, path)
    assert "254" in message and not raw.settings.summary and not raw.settings.folder and not raw.parts


def test_missing_file_is_refused(raw):
    assert "nowhere.zmbx" in prepare(raw, "//nowhere.zmbx")


def test_deleted_part_is_noticed_and_numbers_follow(case, zmbx):
    case.empty["bb_break"] = json.dumps([[3, 10, 5], [9, 20, "never"]])
    names = {n: ob.name for n, ob in enumerate(case.parts)}
    for ob in bpy.data.objects:                 # as the editor leaves it: its record tells the order
        if "bb_ordinal" in ob:
            ob["mb_part_ordinal"], ob["mb_part_source"] = ob["bb_ordinal"], "0"
    bpy.data.objects.remove(case.parts[5])
    assert "deleted" in refused(bpy.ops.breakbricks.preview)
    assert prepare(case, zmbx) is None and summary(case)["parts"] == 253
    assert json.loads(case.empty["bb_break"]) == [[3, 9, 5], [8, 19, "never"]]
    assert case.parts[9].name == names[10]


def test_paths_are_stored_relative(case, tmp_path, zmbx):
    same_drive = os.path.splitdrive(zmbx)[0].lower() == os.path.splitdrive(bpy.data.filepath)[0].lower()
    assert case.settings.zmbx_path.startswith("//") == same_drive
    assert os.path.isfile(bpy.path.abspath(case.settings.zmbx_path)) and not os.path.isabs(case.settings.folder)


def test_save_as_into_another_folder_keeps_the_model_file(case, tmp_path, zmbx):
    """Blender does not turn relative paths in properties of add-ons when a file is saved elsewhere"""
    deeper = tmp_path / "a" / "b" / "c"
    deeper.mkdir(parents=True)
    assert prepare(case, shutil.copy(zmbx, str(tmp_path / "model.zmbx"))) is None
    assert case.settings.zmbx_path.startswith("//")         # same drive
    bpy.ops.wm.save_as_mainfile(filepath=str(deeper / "moved.blend"))
    assert bpy.ops.breakbricks.prepare() == {"FINISHED"}
    assert os.path.isfile(bpy.path.abspath(case.settings.zmbx_path))
    case.settings.zmbx_path = "//typed_wrong.zmbx"          # only an untouched path is looked up again
    assert "typed_wrong.zmbx" in refused(bpy.ops.breakbricks.prepare)


def test_unsaved_blend_is_refused(raw, zmbx):
    bpy.ops.wm.read_homefile(use_empty=True)
    empty = bpy.data.objects.new("M", None)
    bpy.context.scene.collection.objects.link(empty)
    empty["mb_import"] = True
    bpy.context.view_layer.objects.active = empty
    empty.breakbricks.zmbx_path = zmbx
    assert "Save the .blend file first" in refused(bpy.ops.breakbricks.prepare)


def test_closing_the_work_ends_the_child(case):
    """Esc closes the generator: the process must be gone and nothing may be left over"""
    from breakbricks.bl import prepare_op
    work = prepare_op.work(bpy.context, case.empty)
    before = open(os.path.join(case.files, "model.json"), "rb").read()
    for _ in range(3):
        next(work)
    work.close()
    assert open(os.path.join(case.files, "model.json"), "rb").read() == before
    assert not os.path.exists(os.path.join(case.files, "new", "cancel")) and job.State.running is False
