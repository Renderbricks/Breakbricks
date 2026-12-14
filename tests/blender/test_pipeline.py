import hashlib
import json
import os

import bpy
import numpy as np
import pytest
from mathutils import Vector
from shot import ball, drain, keyed
from test_prepare import refused

from breakbricks.bbcore import simulate
from breakbricks.bbcore.constants import NEVER
from breakbricks.bl import bake, job, pipeline, sample, scene, simulate_op


def planned(case):
    """(prepared, sampled, net, break frames, held, plan)"""
    prepared = scene.load(case.empty)
    first, last = bpy.context.scene.frame_start, bpy.context.scene.frame_end
    sampled = drain(sample.sample(bpy.context, prepared, first, last))
    net, frames, held, _, plan, _ = pipeline.plan(bpy.context, prepared, sampled, first, last)
    return prepared, sampled, net, frames, held, plan


def preview(case):
    assert bpy.ops.breakbricks.preview() == {"FINISHED"}
    return json.loads(case.settings.preview)


def digest(path):
    with open(path, "rb") as handle:
        return hashlib.sha256(handle.read()).hexdigest()


def curves(case):
    return [bake.fingerprint(ob) for ob in case.parts]


def test_preview_needs_no_simulation(case):
    ball(case)
    found = preview(case)
    assert found["opens"] > 50 and 10 <= found["first"] <= 60 and found["last"] <= 63
    assert 0 < found["released"] < 254 and found["anchored"] > 0 and found["falls"] == 0
    assert not os.path.exists(os.path.join(case.files, "raw.npz"))


def test_the_current_frame_is_restored(case):
    ball(case)
    bpy.context.scene.frame_set(42)
    preview(case)
    assert bpy.context.scene.frame_current == 42


def test_hold_group_stays_in_one_piece(case):
    ball(case)
    _, _, net, frames, _, _ = planned(case)
    opened = np.unique(net.pairs[frames < NEVER])[:60]
    case.activate(*[case.parts[n] for n in opened])
    assert bpy.ops.breakbricks.group_from_selection() == {"FINISHED"}
    case.settings.groups[0].behaviour = "HOLD"
    _, _, net, after, _, _ = planned(case)
    inside = np.isin(net.pairs, opened).all(1)
    border = np.isin(net.pairs, opened).sum(1) == 1
    assert inside.sum() > 10 and (after[inside] == NEVER).all()
    assert (after[~inside] == frames[~inside]).all() and (after[border] < NEVER).any()


def test_anchor_lowest_none_and_group(case):
    ball(case)
    prepared, _, _, _, held, plan = planned(case)
    low = pipeline.lowest(prepared)
    assert 0 < held.sum() < 60 and (low[held] <= low.min() + 1).all() and not plan.dynamic[0].any()
    case.settings.anchor_mode = "NONE"
    assert planned(case)[-1].dynamic[0].all()
    case.activate(case.parts[9])
    bpy.ops.breakbricks.group_from_selection()
    case.settings.groups[0].anchored = True
    held, plan = planned(case)[-2:]
    assert np.flatnonzero(held).tolist() == [9] and not plan.dynamic[0].any()


def test_job_is_in_real_size(case):
    ball(case)
    prepared, sampled, *_ = planned(case)
    setup = pipeline.job(bpy.context, prepared, sampled, 1, 100)
    assert np.ptp(setup.rest[:, :3], axis=0).max() > 200            # mm, a model of 30 cm
    floor = setup.colliders[-1]
    assert floor.shape[0] == "BOX" and floor.poses[0, 2] + 500 == pytest.approx(pipeline.lowest(prepared).min())
    push = setup.colliders[0]
    assert push.shape[0] == "BALL" and push.shape[1][0] == pytest.approx(30, rel=1e-3) and len(push.poses) == 100


def add_mesh(name, points, faces, collection):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(points, [], faces)
    ob = bpy.data.objects.new(name, mesh)
    collection.objects.link(ob)
    return ob


def test_obstacles_become_slab_hull_or_mesh(case):
    home = bpy.data.collections.new("Obstacles")
    bpy.context.scene.collection.children.link(home)
    square = [(-1, -1, 0), (1, -1, 0), (1, 1, 0), (-1, 1, 0)]
    plane = add_mesh("Plane", square, [(3, 2, 1, 0)], home)         # its normal looks down: must not matter
    plane.location.z = -0.5
    add_mesh("Wedge", [(0, 0, 0), (1, 0, 0), (0, 1, 0), (0, 0, 1)], [(0, 1, 2), (0, 1, 3), (1, 2, 3), (0, 2, 3)], home)
    add_mesh("Valley", [(-1, 0, 1), (0, 0, 0), (1, 0, 1), (-1, 1, 1), (0, 1, 0), (1, 1, 1)],
             [(0, 1, 4, 3), (1, 2, 5, 4)], home)
    add_mesh("Nothing", [(0, 0, 0)], [], home)
    case.activate(case.empty)
    case.settings.colliders.add().collection = home
    _, sampled, *_ = planned(case)
    assert sorted(c.shape[0] for c in sampled.colliders) == ["HULL", "HULL", "MESH"]
    slab = next(c for c in sampled.colliders if c.shape[0] == "HULL" and len(c.shape[1]) == 8)
    z = slab.shape[1][:, 2] + slab.poses[0, 2]
    assert z.max() == pytest.approx(-500) and z.min() == pytest.approx(-500 - sample.SLAB_MM)
    assert any("Nothing" in note for note in sampled.notes)


def test_simulate_writes_raw_and_keys(case):
    ball(case)
    assert bpy.ops.breakbricks.simulate() == {"FINISHED"}
    raw = simulate.load_raw(os.path.join(case.files, "raw.npz"))
    poses = raw.poses
    assert poses.shape == (100, 254, 7) and raw.frame_start == 1
    with np.load(os.path.join(case.files, "plan.npz")) as plan:         # what Preview shows is what happens
        assert all((plan[name] == getattr(raw.plan, name)).all() for name in plan.files)
    moved = np.abs(poses[-1, :, :3] - poses[0, :, :3]).max(1) > 1
    assert 20 < moved.sum() < 254 and "parts move" in case.settings.result
    assert sum(scene.animated(ob) for ob in case.parts) >= moved.sum()


def test_cancel_leaves_everything_as_it_was(case):
    ball(case)
    bpy.ops.breakbricks.simulate()
    files = [os.path.join(case.files, name) for name in ("raw.npz", "raw.json", "job.npz")]
    before = [digest(path) for path in files], curves(case)
    case.settings.friction = 0.2
    work = simulate_op.BREAKBRICKS_OT_simulate.work(None, bpy.context)
    for step in work:                           # until the child process calculates
        if step is not job.WAIT and step[0] == "Simulating" and step[1] > 2:
            break
    work.close()
    assert before == ([digest(path) for path in files], curves(case))


def test_dead_engine_process_is_reported(case, monkeypatch):
    ball(case)
    bpy.ops.breakbricks.simulate()
    before = digest(os.path.join(case.files, "raw.npz")), curves(case)
    real = pipeline.job

    def broken(*args):
        setup = real(*args)
        setup.pieces[3] = [np.zeros((4, 3), np.float32)]
        return setup
    monkeypatch.setattr(pipeline, "job", broken)
    assert "part 3 has no usable collision shape" in refused(bpy.ops.breakbricks.simulate)
    assert before == (digest(os.path.join(case.files, "raw.npz")), curves(case))


def test_nothing_released_is_said(case):
    bpy.context.scene.frame_end = 20
    assert "Nothing is released" in refused(bpy.ops.breakbricks.simulate)


def test_animated_model_is_refused(case):
    ball(case)
    case.empty.keyframe_insert("location", frame=1)
    case.empty.location.x += 1
    case.empty.keyframe_insert("location", frame=50)
    bpy.context.scene.frame_set(1)
    assert "animated" in refused(bpy.ops.breakbricks.preview)


def test_select_released_follows_the_frame(case):
    ball(case)
    preview(case)
    count = []
    for frame in (1, 40, 100):
        bpy.context.scene.frame_set(frame)
        case.activate(case.empty)
        bpy.ops.breakbricks.select_released()
        count.append(sum(ob.select_get() for ob in case.parts))
    assert count[0] == 0 < count[1] < count[2]


def test_check_rest_selects_a_floating_part(case):
    ball(case)
    bpy.context.scene.frame_end = 200
    bpy.ops.breakbricks.simulate()
    poses = simulate.load_raw(os.path.join(case.files, "raw.npz")).poses
    case.activate(case.empty)
    bpy.ops.breakbricks.check_rest()
    lying = {n for n, ob in enumerate(case.parts) if ob.select_get()}
    assert len(lying) < 254 * 0.15
    # a fallen part, lifted by 40 mm in the last frame
    fallen = [n for n in np.argsort(poses[-1, :, 2]) if n not in lying and poses[0, n, 2] - poses[-1, n, 2] > 20]
    ob = case.parts[fallen[0]]
    bpy.context.scene.frame_set(200)
    ob.location = case.empty.matrix_world.inverted() @ (ob.matrix_world.translation + Vector((0, 0, 0.04)))
    ob.keyframe_insert("location", frame=200)
    case.activate(case.empty)
    bpy.ops.breakbricks.check_rest()
    assert ob.select_get()


def test_a_part_led_away_by_hand_lets_go(case):
    bpy.context.scene.frame_start, bpy.context.scene.frame_end = 1, 60
    top = int(np.argmax(pipeline.lowest(scene.load(case.empty))))
    ob = case.parts[top]
    home = ob.location.copy()
    keyed(ob, (home, home + Vector((0, 0, 100))), (20, 40))
    _, sampled, net, frames, held, _ = planned(case)
    assert list(sampled.driven) == [top] and held[top]
    mine = (net.pairs == top).any(1)
    assert (frames[mine] == 20).all() and (frames[~mine] == NEVER).all()
    way = sampled.driven[top][-1, :3] - sampled.driven[top][0, :3]
    assert np.linalg.norm(way) == pytest.approx(100, abs=0.5)


def test_a_locked_part_stays(case):
    ball(case)
    _, _, _, _, _, plan = planned(case)
    number = int(np.flatnonzero(plan.dynamic[-1])[0])
    case.activate(case.parts[number])
    bpy.ops.breakbricks.lock()
    _, sampled, _, _, held, plan = planned(case)
    assert held[number] and not sampled.driven and not plan.dynamic[:, number].any()
