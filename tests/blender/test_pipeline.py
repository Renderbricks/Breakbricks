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


def breaks_of(case):
    prepared, sampled, *_ = planned(case)
    return pipeline.plan(bpy.context, prepared, sampled, 1, bpy.context.scene.frame_end)[-1]


def test_hold_group_stays_in_one_piece(case):
    ball(case, push=False)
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


def test_a_hold_group_that_is_hit_leaves_whole(case):
    ball(case)
    *_, frames, held, plan = planned(case)
    loose = np.flatnonzero(plan.dynamic[-1] & (plan.labels[-1] == plan.labels[-1][np.flatnonzero(plan.dynamic[-1])[0]]))
    case.activate(*[case.parts[n] for n in loose])
    assert bpy.ops.breakbricks.group_from_selection() == {"FINISHED"}
    case.settings.groups[0].behaviour = "HOLD"
    case.settings.fragment_size = 1
    after, breaks = planned(case)[-1], breaks_of(case)
    assert len(loose) > 1 and len(set(after.labels[-1][loose].tolist())) == 1 and after.dynamic[-1][loose].all()
    assert len(set(breaks.unit[loose].tolist())) == 1 and not breaks.yields[loose].any()


def test_fragments_make_fewer_pieces_than_single_parts(case):
    ball(case)
    pieces = []
    for case.settings.fragment_size in (1, 5):
        pieces.append(preview(case)["pieces"])
    assert pieces[0] > 1.5 * pieces[1] > 0
    case.settings.fragment_size = 5
    before = planned(case)[3]
    case.settings.fragment_seed = 1
    assert (planned(case)[3] != before).any()


def test_what_is_set_by_hand_beats_a_hit(case):
    ball(case)
    _, _, net, frames, _, _ = planned(case)
    one, two = np.flatnonzero(frames < NEVER)[[0, -1]]
    case.empty["bb_break"] = json.dumps([[*net.pairs[one].tolist(), 77], [*net.pairs[two].tolist(), "never"]])
    _, _, net, frames, _, _ = planned(case)
    assert frames[one] == 77 and frames[two] == NEVER and breaks_of(case).firm[[one, two]].all()


def test_a_hit_on_what_is_anchored_frees_nothing_far_away(case):
    ball(case)
    *_, held, plan = planned(case)
    loose = np.flatnonzero(plan.dynamic[-1] & ~held)
    case.activate(*[case.parts[n] for n in range(len(case.parts)) if n not in loose])
    assert bpy.ops.breakbricks.group_from_selection() == {"FINISHED"}
    case.settings.groups[0].anchored = True
    *_, after = planned(case)
    breaks = breaks_of(case)
    assert not after.dynamic[-1][~np.isin(np.arange(254), loose)].any() and not breaks.yields[breaks.anchored].any()


def test_a_control_without_push_only_releases(case):
    ob = ball(case, push=False)
    _, sampled, _, frames, _, _ = planned(case)
    assert not sampled.colliders and not sampled.volumes[0].push and (frames < NEVER).any()
    ob.breakbricks_control.push, ob.breakbricks_control.strength = True, 40
    ob.animation_data_clear()                       # it stands still: pushes all the same
    _, sampled, *_ = planned(case)
    assert sampled.volumes[0].push and sampled.colliders[0].strength == 40 and len(sampled.colliders[0].poses) == 1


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


@pytest.mark.parametrize("corners", [64, 256, 300, 400])
def test_round_floors_stand_whatever_their_number_of_corners(case, corners):
    """Rapier loses a side of a hull that has more than 255 corners, and with it the floor"""
    from breakbricks.bbcore import engine_rapier
    turn = np.arange(corners) * 2 * np.pi / corners
    rim = [(2.1 * np.cos(t), 2.1 * np.sin(t)) for t in turn]
    home = bpy.data.collections.new("Obstacles")
    bpy.context.scene.collection.children.link(home)
    add_mesh("Flat", [(x, y, -0.5) for x, y in rim], [tuple(range(corners))], home)
    k = np.arange(corners).tolist()
    sides = [(n, (n + 1) % corners, (n + 1) % corners + corners, n + corners) for n in k]
    add_mesh("Thick", [(x, y, z) for z in (-0.035, 0) for x, y in rim],
             [tuple(k[::-1]), tuple(n + corners for n in k), *sides], home)
    case.activate(case.empty)
    case.settings.colliders.add().collection = home
    _, sampled, *_ = planned(case)
    flat, thick = sorted(sampled.colliders, key=lambda c: c.shape[0] == "MESH" or np.ptp(c.shape[1][:, 2]) < 100)
    assert flat.shape[0] == "HULL" and thick.shape[0] == ("HULL" if corners < 256 else "MESH")
    for hull in (c.shape[1] for c in (flat, thick) if c.shape[0] == "HULL"):
        high = np.ptp(hull[:, 2])
        assert engine_rapier.volume(hull) == pytest.approx(np.pi * 2100 ** 2 * high, rel=3e-3)


def test_simulate_writes_raw_and_keys(case):
    ball(case)
    case.settings.hold_n = case.settings.impact = 0                     # nothing gives way
    assert bpy.ops.breakbricks.simulate() == {"FINISHED"}
    raw = simulate.load_raw(os.path.join(case.files, "raw.npz"))
    poses = raw.poses
    assert poses.shape == (100, 254, 7) and raw.frame_start == 1
    with np.load(os.path.join(case.files, "plan.npz")) as plan:         # what Preview shows is what happens
        assert all((plan[name] == getattr(raw.plan, name)).all() for name in plan.files)
    moved = np.abs(poses[-1, :, :3] - poses[0, :, :3]).max(1) > 1
    assert 20 < moved.sum() < 254 and "parts move" in case.settings.result
    assert sum(scene.animated(ob) for ob in case.parts) >= moved.sum()


def test_under_pressure_connections_open_earlier_never_later(case):
    ball(case)
    case.settings.hold_n = 1                                            # so that surely something gives way
    planned_at = breaks_of(case).frame
    assert bpy.ops.breakbricks.simulate() == {"FINISHED"}
    raw = simulate.load_raw(os.path.join(case.files, "raw.npz"))
    last = raw.frame_start + len(raw.poses) - 1
    known = planned_at <= last
    assert (raw.opened_at[known] <= np.maximum(planned_at[known], 1)).all() and (raw.opened_at < NEVER).sum() > known.sum()
    assert f"{len(raw.yielded)} gave way" in case.settings.result and len(raw.yielded) > 0


def test_the_impact_slider_becomes_a_hold(case):
    """A fall from the model's own length is the measure; 50 % holds 1.41 times what that asks"""
    assert case.settings.impact == 50
    prepared, sampled, net, *_ = planned(case)
    setup, breaks = pipeline.job(bpy.context, prepared, sampled, 1, 100), breaks_of(case)
    joints, hold = pipeline.impact(prepared, net)
    assert hold == pytest.approx(8 / 32 ** 0.5 * 2.849, rel=0.02)       # run 261220_impact_load
    assert (joints.pairs == breaks.pairs).all()
    assert np.allclose(joints.centre, setup.rest[:, :3], atol=1e-3)     # the same space as the simulation
    stud = joints.kind == 0
    step = joints.centre[joints.pairs[stud, 1]] - joints.centre[joints.pairs[stud, 0]]
    assert ((step * joints.way[stud]).sum(1) > 0).mean() > 0.95
    case.settings.impact = 0
    assert pipeline.impact(prepared, net) == (None, 0.0)


def test_chunks_break_on_impact_but_not_what_holds(case):
    ball(case)
    case.settings.impact = 100
    assert bpy.ops.breakbricks.simulate() == {"FINISHED"}
    raw = simulate.load_raw(os.path.join(case.files, "raw.npz"))
    assert raw.on_impact.sum() > 5 and f"{raw.on_impact.sum()} connections opened on impact" in case.settings.result
    net = scene.load(case.empty).net
    inside = np.unique(net.pairs[raw.on_impact])
    case.activate(*[case.parts[n] for n in inside])
    assert bpy.ops.breakbricks.group_from_selection() == {"FINISHED"}
    case.settings.groups[0].behaviour = "HOLD"
    assert bpy.ops.breakbricks.simulate() == {"FINISHED"}
    raw = simulate.load_raw(os.path.join(case.files, "raw.npz"))
    assert not raw.on_impact[np.isin(net.pairs, inside).all(1)].any()


def test_cancel_leaves_everything_as_it_was(case):
    ball(case)
    bpy.ops.breakbricks.simulate()
    files = [os.path.join(case.files, name) for name in ("raw.npz", "raw.json", "job.npz")]
    before = [digest(path) for path in files], curves(case)
    case.settings.friction = 0.2
    work = simulate_op.BREAKBRICKS_OT_simulate.work(None, bpy.context)
    for step in work:                           # until the child process calculates
        if step is not job.WAIT and step[0].startswith("Frame ") and step[1] > 2:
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
