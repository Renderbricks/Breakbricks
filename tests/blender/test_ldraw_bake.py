"""An LDraw model from the scene to keys and back, with parts below nested Empties and below other parts."""
import json

import bpy
import ldraw_fixture
import numpy as np
import pytest
from shot import ball, drain, keyed
from test_bake import channels
from test_prepare import refused

from breakbricks.bl import bake, scene

STYLES = pytest.mark.parametrize("style", ["ref", "name"])


def prepared_wall(style, folder, **how):
    empty = ldraw_fixture.build(style, str(folder), **how)
    bpy.context.view_layer.objects.active = next(ob for ob in empty.children_recursive if ob.type == "MESH")
    assert bpy.ops.breakbricks.prepare() == {"FINISHED"}
    return empty


@STYLES
def test_the_wall_is_prepared_without_a_file(tmp_path, style):
    empty = prepared_wall(style, tmp_path, extras=False)
    found = json.loads(empty.breakbricks.summary)
    assert (found["kind"], found["parts"], found["connections"], found["groups"]) == ("ldraw", 7, 8, 1)
    assert scene.kind_of(empty) == "ldraw" and scene.load(empty).net.n_parts == 7
    assert sorted(ob["bb_ordinal"] for ob in bpy.data.objects if "bb_ordinal" in ob) == list(range(7))


@STYLES
@pytest.mark.parametrize("joined", [False, True])
def test_every_part_goes_where_it_should_whatever_it_hangs_below(tmp_path, style, joined):
    empty = prepared_wall(style, tmp_path, extras=False, joined=joined)
    prepared = scene.load(empty)
    before = {ob.name: np.array(ob.matrix_world) for ob in prepared.objects}
    basis = {ob.name: ob.matrix_basis.copy() for ob in prepared.objects}
    poses = np.repeat(bake.rest_pose(prepared, np.float32)[None], 6, 0)
    carrier, _ = bake.carriers(prepared)
    assert (carrier >= 0).sum() == (2 if joined else 0)
    # everything but one carried part moves; the part that stands is held in place against what it hangs below
    still = int(np.flatnonzero(carrier >= 0)[-1]) if joined else 0
    for n in range(7):
        if n != still:
            poses[2:, n, 2] += 10 + n
            poses[2:, n, 3:] = np.sqrt(0.5), 0, 0, np.sqrt(0.5)
    report = drain(bake.write(prepared, poses, 1))
    assert report.written == (7 if joined else 6)
    want = bake.world_of(prepared, poses, np.arange(7))
    for frame in (1, 2, 3, 6):
        bpy.context.scene.frame_set(frame)
        for n, ob in enumerate(prepared.objects):
            now = np.array(ob.matrix_world)
            assert np.abs(now[:3, 3] - want[frame - 1, n][:3, 3]).max() < 1e-5
            assert np.abs(now[:3, :3] - want[frame - 1, n][:3, :3]).max() < 1e-5 * np.abs(now[:3, :3]).max()
    assert bake.restore(empty) == report.written
    bpy.context.view_layer.update()
    assert all(ob.matrix_basis == basis[ob.name] for ob in prepared.objects)
    assert all(np.allclose(ob.matrix_world, before[ob.name], atol=1e-6) for ob in prepared.objects)


class Shot:
    """What shot.ball needs"""
    def __init__(self, empty):
        self.empty, self.settings = empty, empty.breakbricks
        self.parts = scene.load(empty).objects

    @staticmethod
    def activate(*objects):
        for ob in bpy.context.selected_objects:
            ob.select_set(False)
        for ob in objects:
            ob.select_set(True)
        bpy.context.view_layer.objects.active = objects[0]

    def worlds(self, frame):
        bpy.context.scene.frame_set(frame)
        return np.array([ob.matrix_world for ob in self.parts])


def broken_wall(style, folder, **how):
    shot = Shot(prepared_wall(style, folder, **how))
    ball(shot, radius=0.02)
    assert bpy.ops.breakbricks.simulate() == {"FINISHED"}
    assert any(scene.animated(ob) for ob in shot.parts)
    return shot


@STYLES
def test_a_mirrored_and_a_stretched_part_land_where_the_poses_say(tmp_path, style):
    empty = prepared_wall(style, tmp_path)
    prepared = scene.load(empty)
    size = np.array([np.linalg.det(np.array(ob.matrix_world)[:3, :3]) for ob in prepared.objects])
    assert (size < 0).sum() == 1
    poses = np.repeat(bake.rest_pose(prepared, np.float32)[None], 6, 0)
    poses[2:, :, 2] += 10
    poses[2:, :, 3:] = np.sqrt(0.5), 0, 0, np.sqrt(0.5)
    drain(bake.write(prepared, poses, 1))
    want = bake.world_of(prepared, poses, np.arange(len(size)))
    bpy.context.scene.frame_set(5)
    for n, ob in enumerate(prepared.objects):
        assert np.abs(np.array(ob.matrix_world)[:3, 3] - want[4, n][:3, 3]).max() < 1e-5, ob.name
        assert np.abs(np.array(ob.matrix_world)[:3, :3] - want[4, n][:3, :3]).max() < 1e-5, ob.name


@STYLES
def test_the_result_moves_along_and_restore_brings_all_back(tmp_path, style):
    empty = prepared_wall(style, tmp_path)
    shot = Shot(empty)
    before = [channels(ob) for ob in shot.parts]
    ball(shot, radius=0.02)
    assert bpy.ops.breakbricks.simulate() == {"FINISHED"}
    assert len([a for a in bpy.data.actions if a.name.startswith("BB ")]) == 1
    end = shot.worlds(80)
    empty.location.x += 2
    assert bpy.ops.breakbricks.apply_repair() == {"FINISHED"}
    after = shot.worlds(80)
    assert np.allclose(after[:, 0, 3] - end[:, 0, 3], 2, atol=1e-4) and np.allclose(after[:, 1:], end[:, 1:], atol=1e-4)
    assert bpy.ops.breakbricks.restore() == {"FINISHED"}
    assert [channels(ob) for ob in shot.parts] == before
    assert not [a for a in bpy.data.actions if a.name.startswith("BB ")]


@STYLES
def test_a_copy_gets_its_own_data_and_leaves_the_original_alone(tmp_path, style):
    shot = broken_wall(style, tmp_path)
    before = shot.worlds(80)
    shot.activate(shot.empty, *shot.empty.children_recursive)
    bpy.ops.object.duplicate()
    copy = next(ob for ob in bpy.context.selected_objects if ob.type == "EMPTY" and ob.breakbricks.folder)
    shot.activate(copy)
    assert copy != shot.empty and scene.active_model(bpy.context) == copy
    assert "copy" in refused(bpy.ops.breakbricks.simulate)
    assert bpy.ops.breakbricks.prepare() == {"FINISHED"}
    copy.location.z += 0.005                            # still in the way of the ball
    bpy.context.view_layer.update()
    assert bpy.ops.breakbricks.simulate() == {"FINISHED"}
    assert (shot.worlds(80) == before).all()
    assert bpy.ops.breakbricks.restore(hand=True) == {"FINISHED"}
    assert not any(scene.animated(ob) for ob in copy.children_recursive) and (shot.worlds(80) == before).all()


@STYLES
def test_a_part_of_a_submodel_keyed_by_hand_leads(tmp_path, style):
    empty = prepared_wall(style, tmp_path, extras=False)
    shot = Shot(empty)
    sub = bpy.data.objects["corner.ldr" if style == "ref" else "course.ldr"]
    ob = next(ob for ob in sub.children if "bb_ordinal" in ob)
    home = ob.location.copy()
    keyed(ob, (home, home + type(home)((0.1, 0, 0))),
          (10, 30))
    mark = bake.fingerprint(ob)
    bpy.context.scene.frame_start, bpy.context.scene.frame_end = 1, 60
    shot.activate(empty)
    assert bpy.ops.breakbricks.simulate() == {"FINISHED"}
    assert bake.fingerprint(ob) == mark and "1 locked" in empty.breakbricks.result
    way = shot.worlds(60)[ob["bb_ordinal"]][:3, 3] - shot.worlds(1)[ob["bb_ordinal"]][:3, 3]
    assert np.linalg.norm(way) == pytest.approx(0.1, abs=1e-5)


# -- found by the review of the branch ------------------------------------------------------------------------------
def test_a_locked_part_stays_where_it_is_although_it_hangs_below_another(tmp_path):
    empty = prepared_wall("name", tmp_path, extras=False, joined=True)
    shot = Shot(empty)
    child = next(ob for ob in shot.parts if "bb_ordinal" in ob.parent)
    carrier, before = child.parent, shot.worlds(1)
    ball(shot, radius=0.03)
    shot.activate(child)
    assert bpy.ops.breakbricks.lock() == {"FINISHED"}
    shot.activate(empty)
    empty.breakbricks.anchor_mode = "NONE"                  # so that the carrier would fall
    assert bpy.ops.breakbricks.simulate() == {"FINISHED"}
    n = child["bb_ordinal"]
    assert not scene.animated(carrier) and bake.LOCKED not in carrier
    assert all(np.allclose(shot.worlds(frame)[n], before[n], atol=1e-6) for frame in (20, 50, 100))
    shot.activate(child)
    bpy.ops.breakbricks.unlock()
    shot.activate(empty)
    assert bpy.ops.breakbricks.simulate() == {"FINISHED"} and scene.animated(carrier) and scene.animated(child)


def test_a_carrier_animated_by_hand_does_not_make_its_parts_look_moved(tmp_path):
    empty = prepared_wall("name", tmp_path, extras=False, joined=True)
    shot = Shot(empty)
    child = next(ob for ob in shot.parts if "bb_ordinal" in ob.parent)
    rest = scene.load(empty).rest_world
    home = child.parent.location.copy()
    keyed(child.parent, (home, home + type(home)((0.2, 0, 0))), (5, 25))
    for frame in (1, 30):
        bpy.context.scene.frame_set(frame)
        assert np.allclose(scene.load(empty).rest_world, rest, atol=1e-6)
