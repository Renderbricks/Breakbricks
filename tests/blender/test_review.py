"""What the review of 14.12.2026 found: copies, undo, other versions of the file, odd obstacles."""
import json
import os

import bpy
import numpy as np
import pytest
from shot import ball, box, keyed
from test_bake import worlds
from test_pipeline import add_mesh, planned, preview
from test_prepare import refused

from breakbricks.bl import bake, job, sample, scene


def copy_of(case):
    """Duplicate the whole model, as Shift D does"""
    before = set(bpy.data.objects)
    case.activate(case.empty, *case.parts)
    bpy.ops.object.duplicate()
    empty = next(ob for ob in bpy.data.objects if ob not in before and ob.type == "EMPTY")
    empty.location.x += 2
    bpy.context.view_layer.update()
    case.activate(empty)
    return empty


def moving(case):
    return sum(scene.animated(ob) for ob in case.parts)


def down(case, control, frames=(30, 50)):
    """Another way for the control object: from above into the model"""
    control.animation_data_clear()
    bpy.context.scene.frame_set(1)
    low, high = box(case)
    middle = (low + high) / 2
    keyed(control, ((middle[0], middle[1], high[2] + .05), (middle[0], middle[1], low[2])), frames)
    case.activate(case.empty)


def collection(name="Obstacles"):
    home = bpy.data.collections.new(name)
    bpy.context.scene.collection.children.link(home)
    return home


# -- copies and whose keys are whose --------------------------------------------------------------------------------
@pytest.mark.parametrize("own_action", [True, False])
def test_restore_on_a_copy_leaves_the_original_alone(case, own_action):
    ball(case)
    bpy.ops.breakbricks.simulate()
    case.parts[int(np.flatnonzero([scene.animated(ob) for ob in case.parts])[0])][bake.LOCKED] = True
    count, before = moving(case), worlds(case, [100])
    edit = bpy.context.preferences.edit
    was, edit.use_duplicate_action = edit.use_duplicate_action, own_action
    try:
        copy = copy_of(case)
        assert bpy.ops.breakbricks.restore(hand=True) == {"FINISHED"}
    finally:
        edit.use_duplicate_action = was
    assert moving(case) == count and (worlds(case, [100]) == before).all()
    assert not any(scene.animated(ob) for ob in copy.children)


def test_simulate_on_a_copy_asks_for_data_of_its_own(case, zmbx):
    ball(case)
    bpy.ops.breakbricks.simulate()
    count, before = moving(case), worlds(case, [100])
    copy = copy_of(case)
    copy.breakbricks.zmbx_path = zmbx
    assert "copy" in refused(bpy.ops.breakbricks.simulate)
    assert bpy.ops.breakbricks.prepare() == {"FINISHED"}
    copy.location.x -= 2
    bpy.context.view_layer.update()
    assert bpy.ops.breakbricks.simulate() == {"FINISHED"}
    assert moving(case) == count and (worlds(case, [100]) == before).all()
    assert any(scene.animated(ob) for ob in copy.children)
    assert not any(bake.is_hand(ob) for ob in copy.children)
    case.activate(case.empty)
    assert bpy.ops.breakbricks.apply_repair() == {"FINISHED"}
    assert (worlds(case, [100]) == before).all()


def test_restore_after_the_action_was_renamed(case):
    ball(case)
    bpy.ops.breakbricks.simulate()
    actions = len(bpy.data.actions)
    next(ob for ob in case.parts if scene.animated(ob)).animation_data.action.name = "My Crash"
    assert bpy.ops.breakbricks.restore() == {"FINISHED"}
    assert moving(case) == 0 and len(bpy.data.actions) == actions - 1


def test_changed_interpolation_is_work_by_hand(case):
    ball(case)
    bpy.ops.breakbricks.simulate()
    ob = next(ob for ob in case.parts if scene.animated(ob))
    assert not bake.is_hand(ob)
    bake.curves_of(ob)[0].keyframe_points[0].interpolation = "CONSTANT"
    assert bake.is_hand(ob)


# -- a result belongs to the scene it was made in -------------------------------------------------------------------
def test_apply_refuses_the_simulation_of_another_version(case):
    control = ball(case)
    bpy.ops.breakbricks.simulate()
    bpy.ops.wm.save_mainfile()
    first = bpy.data.filepath
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(case.folder, "shot_v02.blend"))
    down(case, control)
    assert bpy.ops.breakbricks.simulate() == {"FINISHED"}
    assert bpy.ops.breakbricks.apply_repair() == {"FINISHED"}
    bpy.ops.wm.open_mainfile(filepath=first)
    case = type(case)(case.folder)
    before = worlds(case, [100])
    for operator in (bpy.ops.breakbricks.apply_repair, bpy.ops.breakbricks.check_rest):
        assert "Simulate" in refused(operator)
    assert (worlds(case, [100]) == before).all()


def test_prepare_is_a_step_of_its_own_for_undo():
    assert "UNDO" in bpy.types.BREAKBRICKS_OT_prepare.bl_options


def test_a_part_moved_after_it_fell_once_stays_where_it_was_put(case, zmbx):
    control = ball(case)
    bpy.ops.breakbricks.simulate()
    fell = [ob for ob in case.parts if scene.animated(ob)]
    down(case, control)
    bpy.ops.breakbricks.simulate()
    bpy.context.scene.frame_set(1)
    ob = next(ob for ob in fell if not scene.animated(ob))
    ob.location.x += 0.05 / case.empty.matrix_world.to_scale().x
    bpy.context.view_layer.update()
    place = ob.matrix_world.copy()
    case.activate(case.empty)
    case.settings.zmbx_path = zmbx
    assert bpy.ops.breakbricks.prepare() == {"FINISHED"}
    assert json.loads(case.settings.summary)["moved"] == 1
    bpy.ops.breakbricks.simulate()
    bpy.context.scene.frame_set(1)
    assert np.abs(np.array(ob.matrix_world) - np.array(place)).max() < 1e-6


# -- obstacles and control objects ----------------------------------------------------------------------------------
def test_a_thin_fast_blade_opens_everything_on_its_way(case):
    opened = []
    for frames in (300, 5):
        control = ball(case, spread=0, push=False)
        control.empty_display_type, control.empty_display_size, control.scale = "CUBE", 1, (0.001, 0.2, 0.2)
        low, high = box(case)
        middle = (low + high) / 2
        control.animation_data_clear()
        keyed(control, ((low[0] - .01, *middle[1:]), (high[0] + .01, *middle[1:])), (1, 1 + frames))
        bpy.context.scene.frame_end = 310
        case.activate(case.empty)
        opened.append(preview(case)["opens"])
        bpy.data.objects.remove(control)
    assert opened[0] == opened[1] > 400


def test_a_detailed_obstacle_needs_no_square_matrix(case):
    bpy.ops.mesh.primitive_grid_add(x_subdivisions=299, y_subdivisions=299, size=3)
    ob = bpy.context.object
    for i, vertex in enumerate(ob.data.vertices):
        vertex.co.z = 0.02 * np.sin(i)
    graph = bpy.context.evaluated_depsgraph_get()
    kind, (points, faces) = sample.mesh_shape(ob.evaluated_get(graph), np.diag([1000.0, 1000, 1000, 1]), np.zeros(3))
    assert kind == "MESH" and len(points) == 90000 and len(faces) == 2 * 299 ** 2


def test_mirrored_obstacles_stand_where_they_are_seen(case):
    home = collection()
    ground = add_mesh("Ground", [(-2, -2, 0), (2, -2, 0), (2, 2, 0), (-2, 2, 0)], [(0, 1, 2, 3)], home)
    wedge = add_mesh("Wedge", [(0, 0, 0), (1, 0, 0), (0, 1, 0), (0, 0, .5)], [(0, 2, 1), (0, 1, 3), (1, 2, 3), (0, 3, 2)],
                     home)
    ground.scale.z, wedge.scale.x, wedge.location, wedge.rotation_euler = -1, -1, (3, 1, 0), (0.3, 0.2, 0.5)
    case.settings.colliders.add().collection = home
    ball(case)
    prepared, sampled, *_ = planned(case)
    slab, tetra = sampled.colliders[-2:]
    if len(slab.shape[1]) != 8:
        slab, tetra = tetra, slab
    from breakbricks.bbcore import poses as P

    def placed(collider):
        pose = collider.poses[0].astype(float)
        return P.rotate(pose[3:], collider.shape[1]) + pose[:3]
    assert placed(slab)[:, 2].max() < 0.01 and placed(slab)[:, 2].min() < -400
    seen = np.array([wedge.matrix_world @ v.co for v in wedge.data.vertices]) * prepared.mm
    found = placed(tetra)
    assert max(np.linalg.norm(found - corner, axis=1).min() for corner in seen) < 0.01


def test_collider_with_two_models_in_the_file(case, zmbx):
    copy = copy_of(case)
    copy.breakbricks.zmbx_path = zmbx
    bpy.ops.breakbricks.prepare()
    ground = add_mesh("Ground", [(-2, -2, 0), (2, -2, 0), (2, 2, 0), (-2, 2, 0)], [(0, 1, 2, 3)], collection())
    case.activate(ground)
    assert not bpy.ops.breakbricks.collider_add.poll()
    part = copy.children[0]
    case.activate(ground, part)                             # the obstacle is the active one
    assert bpy.ops.breakbricks.collider_add() == {"FINISHED"}
    assert [entry.collection.name for entry in copy.breakbricks.colliders] == ["Obstacles"]
    assert not case.settings.colliders
    case.activate(ground)                                   # known from here on
    assert scene.active_model(bpy.context) == copy


def test_objects_switched_off_take_no_part_and_that_is_said(case):
    control = ball(case)
    ground = add_mesh("Ground", [(-2, -2, 0), (2, -2, 0), (2, 2, 0), (-2, 2, 0)], [(0, 1, 2, 3)], collection())
    case.settings.colliders.add().collection = ground.users_collection[0]
    case.settings.controls.hide_viewport = ground.hide_viewport = True
    _, sampled, *_ = planned(case)
    assert not sampled.volumes and not sampled.colliders
    assert control.name in " ".join(sampled.notes) and ground.name in " ".join(sampled.notes)


def test_a_part_moved_by_hand_and_switched_off_is_refused(case):
    ob = case.parts[200]
    keyed(ob, (ob.location.copy(), ob.location + type(ob.location)((0, 0, 100))), (5, 50))
    ob.hide_viewport = True
    ball(case)
    assert ob.name in refused(bpy.ops.breakbricks.preview)


# -- by hand, and the add-on itself ---------------------------------------------------------------------------------
def test_never_release_holds_the_selection_too(case):
    _, _, net, *_ = planned(case)
    mine = set(range(20, 60))
    case.activate(*[case.parts[n] for n in mine])
    assert bpy.ops.breakbricks.keep() == {"FINISHED"}
    kept = {tuple(entry[:2]) for entry in json.loads(case.empty["bb_break"])}
    assert kept == {tuple(pair) for pair in net.pairs.tolist() if mine & set(pair)}


def test_switching_the_addon_off_during_a_job_does_not_block_it(case):
    import breakbricks
    job.State.running = True
    try:
        breakbricks.unregister()
        breakbricks.register()
        assert not job.State.running
    finally:
        job.State.running = False
