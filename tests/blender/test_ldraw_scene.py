"""Which Empty is the model and which objects are its parts, for a model of an LDraw importer."""
import json

import bpy
import ldraw_fixture
import numpy as np
import pytest
from mathutils import Matrix
from test_ldraw_bake import STYLES, prepared_wall
from test_prepare import refused

from breakbricks.bl import scene


def summary(empty):
    return json.loads(empty.breakbricks.summary)


def new(name, data=None, parent=None):
    ob = bpy.data.objects.new(name, data)
    bpy.context.scene.collection.objects.link(ob)
    ob.parent = parent
    return ob


def active(ob):
    for other in bpy.context.selected_objects:
        other.select_set(False)
    if ob is not None:
        ob.select_set(True)
    bpy.context.view_layer.objects.active = ob


@STYLES
def test_the_model_is_the_topmost_empty_whatever_is_active(tmp_path, style):
    empty = ldraw_fixture.build(style, str(tmp_path))
    assert len(empty.children_recursive) > 11 and scene.kind_of(empty) == "ldraw"
    for ob in (empty, *empty.children_recursive):
        active(ob)
        assert scene.active_model(bpy.context) == empty, ob.name


@STYLES
def test_a_prepared_model_stays_the_model_below_a_new_empty(tmp_path, style):
    empty = prepared_wall(style, tmp_path)
    empty.parent = new("Rig")
    bpy.context.view_layer.update()
    for ob in empty.children_recursive:
        assert scene.model_of(ob) == empty
    assert scene.load(empty).net.n_parts == (11 if style == "ref" else 10)


@STYLES
def test_what_counts_as_a_part_and_what_is_left_out(tmp_path, style):
    empty = ldraw_fixture.build(style, str(tmp_path))
    objects, names, left_out = scene.ldraw_parts(empty)
    assert len(objects) == (11 if style == "ref" else 10) and left_out == 1
    assert [ob.name for ob in objects] == sorted(ob.name for ob in objects) and "3003.dat" in names


def test_two_kinds_of_models_in_one_file(raw):
    """A Mecabricks model keeps its rules, also with an LDraw part below it"""
    first = raw.empty
    parts = [ob for ob in first.children if ob.type == "MESH"]
    guest = new("00001_3001.dat", parts[0].data, first)
    root = new("other.ldr")
    own = new("00002_3001.dat", parts[0].data, root)
    bpy.context.view_layer.update()
    assert scene.model_of(parts[9]) == scene.model_of(guest) == first and scene.model_of(own) == root
    assert (scene.kind_of(first), scene.kind_of(root)) == ("zmbx", "ldraw")
    assert guest not in scene.find_parts(first)[0]
    alone = new("untouched")
    alone["mb_import"] = True
    assert scene.kind_of(alone) == "zmbx"


@STYLES
def test_numbers_and_handwork_follow_a_deleted_part(tmp_path, style):
    empty = prepared_wall(style, tmp_path)
    objects = scene.load(empty).objects
    assert [ob["bb_ordinal"] for ob in objects] == list(range(len(objects)))
    assert sum("bb_ordinal" in ob for ob in bpy.data.objects) == len(objects)
    empty["bb_break"] = json.dumps([[1, 4, 5], [2, 6, "never"]])
    names = [ob.name for ob in objects]
    bpy.data.objects.remove(objects[2])
    active(empty)
    assert "deleted" in refused(bpy.ops.breakbricks.preview)
    assert bpy.ops.breakbricks.prepare() == {"FINISHED"} and scene.kind_of(empty) == "ldraw"
    assert json.loads(empty["bb_break"]) == [[1, 3, 5]]
    assert [ob.name for ob in scene.load(empty).objects] == names[:2] + names[3:]


@STYLES
def test_a_submodel_moved_after_prepare_is_noticed(tmp_path, style):
    prepared_wall(style, tmp_path)
    sub = bpy.data.objects["corner.ldr" if style == "ref" else "course.ldr"]
    home, parts = sub.location.copy(), [ob for ob in sub.children_recursive if "bb_ordinal" in ob]
    assert parts
    sub.location.x += 0.001
    bpy.context.view_layer.update()
    assert f"{len(parts)} parts were moved since Prepare" in refused(bpy.ops.breakbricks.preview)
    sub.location = home
    bpy.context.view_layer.update()
    assert refused(bpy.ops.breakbricks.preview) is None


@STYLES
def test_the_model_can_be_moved_but_not_scaled(tmp_path, style):
    empty = prepared_wall(style, tmp_path)
    active(empty)
    empty.matrix_world = Matrix.Translation((1, 0, 0)) @ Matrix.Rotation(np.radians(30), 4, "Z") @ empty.matrix_world
    bpy.context.view_layer.update()
    p = scene.load(empty)
    for number, ob in enumerate(p.objects):
        if ob.name.startswith("Cube") or "wall" in ob.name:
            continue
        world = np.array([ob.matrix_world @ v.co for v in ob.data.vertices]) * p.mm
        points = (np.concatenate(p.shapes.pieces(number)) + p.shapes.centre[number]) @ p.to_sim[:3, :3].T + p.to_sim[:3, 3]
        assert (points.min(0) > world.min(0) - 0.1).all() and (points.max(0) < world.max(0) + 0.1).all(), ob.name
    empty.scale *= 2.5
    bpy.context.view_layer.update()
    assert "scaled since Prepare" in refused(bpy.ops.breakbricks.preview)
    assert bpy.ops.breakbricks.prepare() == {"FINISHED"}
    after = scene.load(empty)
    assert after.mm == pytest.approx(400, rel=1e-4) and (after.net.pairs == p.net.pairs).all()


# -- why nothing is a model ----------------------------------------------------------------------------------------
def test_why_not_names_the_reason(tmp_path):
    ldraw_fixture.build("name", str(tmp_path))
    active(None)
    general = "Select a part of a Mecabricks or LDraw model"
    assert scene.why_not(bpy.context) == [general]
    lone = new("00077_3001.dat", bpy.data.meshes[0])
    active(lone)
    assert scene.active_model(bpy.context) is None
    assert scene.why_not(bpy.context) == ["These parts belong to no Empty", "Parent them to one Empty: it is the model"]
    root = new("jet.ldr")                                       # as ldr_tools_blender leaves a model with instances
    points = new("3001.dat_4_instancer", bpy.data.meshes.new("points"), root)
    points.modifiers.new("GeometryNodes", "NODES")
    hidden = new("3001.dat_4_instance", bpy.data.meshes[0], points)
    for ob in (root, points, hidden):
        active(ob)
        assert scene.active_model(bpy.context) is None
        assert scene.why_not(bpy.context) == ["This model is made of Geometry Nodes instances",
                                              "Import it with one object per part"], ob.name
    active(new("Lamp"))
    assert scene.why_not(bpy.context) == [general]
    assert general in (refused(bpy.ops.breakbricks.prepare) or "")


# -- found by the review of the branch ------------------------------------------------------------------------------
@STYLES
def test_a_new_control_object_reaches_50_mm_whatever_scale_the_empty_has(tmp_path, style):
    empty = prepared_wall(style, tmp_path)
    active(empty)
    assert bpy.ops.breakbricks.control_add() == {"FINISHED"}
    assert bpy.context.active_object.empty_display_size == pytest.approx(0.05, rel=1e-3)


@STYLES
def test_what_shares_an_empty_with_a_prepared_model_is_no_part_of_it(tmp_path, style):
    empty = prepared_wall(style, tmp_path)
    everything = new("Set")
    empty.parent = everything
    home = bpy.data.collections.new("Table")
    bpy.context.scene.collection.children.link(home)
    table = bpy.data.objects.new("Table", bpy.data.meshes.new("Table"))
    home.objects.link(table)
    table.parent = everything
    second = new("second.ldr", None, everything)
    guest = new("00001_3001.dat", scene.load(empty).objects[0].data, new("inner.ldr", None, second))
    bpy.context.view_layer.update()
    for ob in (everything, table):
        active(ob)
        assert scene.model_of(ob) is None and scene.active_model(bpy.context) == empty
    assert bpy.ops.breakbricks.collider_add() == {"FINISHED"}
    assert scene.model_of(guest) == scene.model_of(second) == second


def test_an_unevenly_scaled_model_is_refused(tmp_path):
    empty = ldraw_fixture.build("ref", str(tmp_path), extras=False)
    empty.scale = 1, 1, 1.2
    bpy.context.view_layer.update()
    active(empty)
    assert "same on all three axes" in (refused(bpy.ops.breakbricks.prepare) or "")


def test_a_turned_part_is_noticed_also_when_the_parts_are_scaled(tmp_path):
    empty = prepared_wall("ref", tmp_path, extras=False)
    ob = scene.load(empty).objects[3]
    assert max(ob.scale) < 0.01
    ob.matrix_basis = ob.matrix_basis @ Matrix.Rotation(np.pi, 4, "Y")
    bpy.context.view_layer.update()
    assert "1 parts were moved since Prepare" in refused(bpy.ops.breakbricks.preview)


def test_studs_as_objects_are_no_parts(tmp_path):
    """ImportLDraw's option Instance Studs"""
    empty = ldraw_fixture.build("name", str(tmp_path), extras=False)
    objects, _, _ = scene.ldraw_parts(empty)
    for number, name in enumerate(("stud.dat", "stud2a.dat", "stud-logo4.dat")):
        assert scene.model_of(new(f"0001{number}_{name}", objects[0].data, objects[0])) == empty
    bpy.context.view_layer.update()
    assert (len(scene.ldraw_parts(empty)[0]), scene.ldraw_parts(empty)[2]) == (len(objects), 0)


def test_a_mesh_changed_by_hand_is_not_taken_for_its_twin(tmp_path):
    empty = ldraw_fixture.build("name", str(tmp_path), extras=False)
    ob = next(ob for ob in empty.children_recursive if ob.type == "MESH")
    other = bpy.data.objects["00002_3001.dat"]
    assert other.data == ob.data
    other.data = ob.data.copy()                             # the same numbers of corners, another form
    other.data.transform(Matrix.Diagonal((1, 1.5, 1, 1)))
    active(empty)
    assert bpy.ops.breakbricks.prepare() == {"FINISHED"}
    p = scene.load(empty)
    tall = [np.ptp(np.concatenate(p.shapes.pieces(n)), axis=0)[1] for n in (ob["bb_ordinal"], other["bb_ordinal"])]
    assert tall[1] > 1.3 * tall[0]
