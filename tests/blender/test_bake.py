import hashlib
import os

import bpy
import numpy as np
from mathutils import Euler, Vector
from shot import ball, drain, keyed

from breakbricks.bbcore import poses as P
from breakbricks.bl import bake, scene


def some_poses(prepared, frames=30, parts=(5, 7, 100)):
    """Parts that fly a curve between the frames 10 and 20, all others at rest"""
    rest = bake.rest_pose(prepared, np.float32)
    out = np.repeat(rest[None], frames, 0)
    for k, part in enumerate(parts):
        t = np.clip((np.arange(frames) - 9) / 10, 0, 1)
        out[:, part, :3] += np.stack([30 * t, 10 * k * t, -50 * t * t], 1).astype(np.float32)
        angle = 2.5 * t
        out[:, part, 3:] = np.stack([np.cos(angle / 2), np.sin(angle / 2), 0 * t, 0 * t], 1)
    return out


def worlds(case, frames):
    out = []
    for frame in frames:
        bpy.context.scene.frame_set(frame)
        out.append([np.array(ob.matrix_world) for ob in case.parts])
    return np.array(out)


def write(case, poses, first=1):
    prepared = scene.load(case.empty)
    return drain(bake.write(prepared, poses, first))


def digest(path):
    with open(path, "rb") as handle:
        return hashlib.sha256(handle.read()).hexdigest()


def channels(ob):
    return [list(ob.location), list(ob.rotation_euler), list(ob.rotation_quaternion), list(ob.scale),
            list(ob.delta_location), list(ob.delta_rotation_euler), list(ob.delta_rotation_quaternion),
            ob.rotation_mode, np.array(ob.matrix_basis).tolist()]


def expected(prepared, poses, frame):
    """World matrices straight from the definition: turn about the part's centre, in mm"""
    rest = bake.rest_pose(prepared, float)
    out = []
    for n, world in enumerate(prepared.rest_world):
        m = P.matrices(poses[frame - 1, n].astype(float)[None])[0]
        back = np.eye(4)
        back[:3, 3] = -rest[n, :3]
        size = np.diag([prepared.mm] * 3 + [1.0])
        out.append(np.linalg.inv(size) @ m @ back @ size @ world)
    return np.array(out)


def test_written_keys_reproduce_the_poses(case):
    prepared = scene.load(case.empty)
    poses = some_poses(prepared)
    report = write(case, poses)
    assert report.written == 3 and not report.locked
    frames = (1, 10, 13, 20, 30)
    for frame, world in zip(frames, worlds(case, frames), strict=True):
        assert np.abs(world - expected(prepared, poses, frame)).max() < 1e-5


def test_delta_transforms_stay_in_the_sum(case):
    """The Renderbricks add-on jitters parts with delta transforms"""
    ob = case.parts[7]
    ob.delta_rotation_euler = Euler((0.01, 0.02, -0.01))
    ob.delta_location = (0.05, 0, 0.02)
    bpy.context.view_layer.update()
    prepared = scene.load(case.empty)
    poses = some_poses(prepared)
    write(case, poses)
    assert np.abs(worlds(case, [15])[0] - expected(prepared, poses, 15)).max() < 1e-5


def test_unmoved_parts_get_no_curves_and_moving_ones_only_what_they_need(case):
    write(case, some_poses(scene.load(case.empty)))
    animated = [n for n, ob in enumerate(case.parts) if scene.animated(ob)]
    assert animated == [5, 7, 100]
    for curve in bake.curves_of(case.parts[7]):
        assert (curve.keyframe_points[0].co.x, curve.keyframe_points[-1].co.x) == (10, 20)


def test_edited_curve_survives_a_new_write(case):
    prepared = scene.load(case.empty)
    write(case, some_poses(prepared))
    curve = bake.curves_of(case.parts[7])[0]
    curve.keyframe_points[4].co.y += 12
    curve.update()
    mark = bake.fingerprint(case.parts[7])
    report = write(case, some_poses(prepared, parts=(3, 7)))
    assert report.kept_hand == [7] and report.locked == [7] and case.parts[7][bake.LOCKED]
    assert bake.fingerprint(case.parts[7]) == mark
    assert [n for n, ob in enumerate(case.parts) if scene.animated(ob)] == [3, 7]
    assert not scene.animated(case.parts[5])
    assert np.abs(worlds(case, [15])[0][5] - prepared.rest_world[5]).max() < 1e-6


def test_locked_part_is_skipped_until_unlocked(case):
    prepared = scene.load(case.empty)
    case.activate(case.parts[7])
    bpy.ops.breakbricks.lock()
    assert write(case, some_poses(prepared)).locked == [7] and not scene.animated(case.parts[7])
    bpy.ops.breakbricks.unlock()
    assert write(case, some_poses(prepared)).locked == [] and scene.animated(case.parts[7])


def test_unlock_gives_edited_curves_back(case):
    prepared = scene.load(case.empty)
    write(case, some_poses(prepared))
    bake.curves_of(case.parts[7])[0].keyframe_points[4].co.y += 12
    write(case, some_poses(prepared))
    case.activate(case.parts[7])
    bpy.ops.breakbricks.unlock()
    write(case, some_poses(prepared))
    assert np.abs(worlds(case, [15])[0] - expected(prepared, some_poses(prepared), 15)).max() < 1e-5


def test_foreign_animation_is_never_touched(case):
    ob = case.parts[7]
    home = ob.location.copy()
    keyed(ob, (home, home + Vector((50, 0, 0))), (5, 25))
    action, mark = ob.animation_data.action, bake.fingerprint(ob)
    bpy.context.scene.frame_set(1)
    assert write(case, some_poses(scene.load(case.empty))).locked == [7]
    bake.restore(case.empty, hand=True)
    assert ob.animation_data.action == action and bake.fingerprint(ob) == mark


def test_restore_brings_back_the_original(case):
    case.parts[100].rotation_mode = "XYZ"
    before = [channels(ob) for ob in case.parts]
    write(case, some_poses(scene.load(case.empty)))
    bpy.context.scene.frame_set(25)
    case.activate(case.empty)
    assert bpy.ops.breakbricks.restore() == {"FINISHED"}
    assert [channels(ob) for ob in case.parts] == before
    assert not [a for a in bpy.data.actions if a.name.startswith("BB ")]
    assert not any(scene.REST in ob or bake.MARK in ob for ob in case.parts)


def test_restore_keeps_the_hand_layer_unless_told(case):
    prepared = scene.load(case.empty)
    before = [channels(ob) for ob in case.parts]
    write(case, some_poses(prepared))
    bake.curves_of(case.parts[7])[0].keyframe_points[4].co.y += 12
    case.activate(case.empty)
    bpy.ops.breakbricks.restore()
    assert scene.animated(case.parts[7]) and channels(case.parts[5]) == before[5]
    bpy.ops.breakbricks.restore(hand=True)
    assert [channels(ob) for ob in case.parts] == before


def test_repair_reads_but_never_writes_raw(case):
    ball(case)
    bpy.ops.breakbricks.simulate()
    raw = os.path.join(case.files, "raw.npz")
    before, marks = digest(raw), [bake.fingerprint(ob) for ob in case.parts]
    end = worlds(case, [100])[0]
    case.settings.slide = 0.0
    assert bpy.ops.breakbricks.apply_repair() == {"FINISHED"}
    assert digest(raw) == before and [bake.fingerprint(ob) for ob in case.parts] != marks
    assert np.abs(worlds(case, [100])[0] - end).max() < 1e-5         # the pile lies as it lay


def test_repair_after_the_model_was_moved_moves_the_result_along(case):
    ball(case)
    bpy.ops.breakbricks.simulate()
    before = worlds(case, [80])[0]
    case.empty.location.x += 2
    bpy.ops.breakbricks.apply_repair()
    after = worlds(case, [80])[0]
    assert np.allclose(after[:, 0, 3] - before[:, 0, 3], 2, atol=1e-4) and np.allclose(after[:, 1:], before[:, 1:],
                                                                                         atol=1e-4)


def test_simulating_twice_starts_from_the_original(case):
    """The keys of the first run must not count as moved parts or as hand work"""
    ball(case)
    bpy.ops.breakbricks.simulate()
    first = [bake.fingerprint(ob) for ob in case.parts]
    bpy.context.scene.frame_set(70)
    assert bpy.ops.breakbricks.simulate() == {"FINISHED"}
    assert [bake.fingerprint(ob) for ob in case.parts] == first


def test_file_plays_without_the_addon(case, tmp_path):
    import json
    import subprocess
    ball(case)
    bpy.ops.breakbricks.simulate()
    here = worlds(case, [1, 45, 100])
    bpy.ops.wm.save_mainfile()
    out = str(tmp_path / "there.npy")
    code = ("import bpy, sys, numpy as np, json\n"
            "assert not hasattr(bpy.types.Object, 'breakbricks')\n"
            "e = next(o for o in bpy.data.objects if o.get('mb_import'))\n"
            "p = sorted((o for o in e.children if 'bb_ordinal' in o), key=lambda o: o['bb_ordinal'])\n"
            "r = []\n"
            "for f in (1, 45, 100):\n"
            "    bpy.context.scene.frame_set(f); r.append([np.array(o.matrix_world) for o in p])\n"
            f"np.save({json.dumps(out)}, np.array(r))\n")
    subprocess.run([bpy.app.binary_path, "--background", "--factory-startup", bpy.data.filepath, "--python-exit-code",
                    "1", "--python-expr", code], check=True, stdout=subprocess.DEVNULL,
                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    assert np.abs(np.load(out) - here).max() < 1e-6


def test_mirrored_part_is_written_right(case, request):
    """A negative scale on one axis: the rotation must come out proper"""
    ob = case.parts[5]
    ob.scale.x *= -1
    bpy.context.view_layer.update()
    zmbx = request.getfixturevalue("zmbx")
    case.settings.zmbx_path = zmbx
    assert bpy.ops.breakbricks.prepare() == {"FINISHED"}
    prepared = scene.load(case.empty)
    poses = some_poses(prepared)
    write(case, poses)
    assert np.abs(worlds(case, [15])[0] - expected(prepared, poses, 15)).max() < 1e-5
