import json
import os
from dataclasses import replace

import numpy as np
import pytest
from bbcore import chunks, nesting, poses
from bbcore import simulate as S
from bbcore.bonds import Bonds, known
from bbcore.constants import NEVER, EngineSettings

pytestmark = pytest.mark.engine
CORNERS = np.array([[x, y, z] for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)], float)
BRICK = np.array([15.9, 7.9, 4.8])
FLOOR = S.Collider(("BOX", np.array([2000.0, 2000.0, 500.0])), np.array([[0, 0, -500, 1, 0, 0, 0]], float))


def setup(places, half=BRICK, frames=24, colliders=(FLOOR,), gravity=-9810.0, driven=None, substeps=40,
          studs=None, nested=(), cover=()):
    n = len(places)
    rest = np.tile([0, 0, 0, 1.0, 0, 0, 0], (n, 1))
    rest[:, :3] = places
    nested = np.array(nested, np.int32).reshape(-1, 2)
    colour = nesting.colour(n, nested, {p: [q for q in range(n) if q != p] for p in range(n)})
    return S.Setup(1, frames, 24.0, substeps, 1.0, np.array([0, 0, gravity]), 0.5, rest,
                   [[(CORNERS * half).astype(np.float32)] for _ in range(n)],
                   studs or [np.empty((0, 6), np.float32)] * n, nested, colour,
                   np.array(cover, np.int32).reshape(-1, 3), rest, np.full(n, 2.2), list(colliders),
                   dict(driven or {}))


def simulate(job, breaks, **more):
    """breaks: Breaks, or Bonds where the test looks at the record afterwards"""
    from bbcore.engine_rapier import RapierEngine
    engine = RapierEngine(EngineSettings(), job.gravity, job.time_scale / (job.fps * job.substeps), job.friction)
    bonds = breaks if isinstance(breaks, Bonds) else Bonds(breaks, job.frame_start)
    return S.run(job, bonds, engine, **more)


def plan_of(job, pairs=(), frames=(), anchored=(), until=None):
    n = len(job.rest)
    held = np.zeros(n, bool)
    held[list(anchored)] = True
    return known(n, np.array(pairs, np.int32).reshape(-1, 2), np.array(frames, np.int64), held, until)


def test_box_falls_and_rests():
    job = setup([[0, 0, 100]], frames=96)
    out, done = simulate(job, plan_of(job))
    assert done and out.shape == (96, 1, 7) and out.dtype == np.float32
    assert abs(out[-1, 0, 2] - BRICK[2]) < 0.2
    assert poses.travel(out[-24:], np.array([18.0])).max() == 0


def test_fall_has_the_real_speed():
    job = setup([[0, 0, 1000]], frames=7)                       # 6 frames = 0.25 s: 306 mm, less the little damping
    out, _ = simulate(job, plan_of(job))
    assert 1000 - out[-1, 0, 2] == pytest.approx(306.6, rel=0.01)


def test_anchored_parts_are_bit_exact():
    job = setup([[0, 0, 50.123456789], [0, 0, 80]])
    out, _ = simulate(job, plan_of(job, anchored=[0]))
    assert (out[:, 0] == job.rest[0].astype(np.float32)).all() and out[-1, 1, 2] < 79


def test_nothing_moves_before_the_first_break():
    job = setup([[0, 0, 100], [32, 0, 100], [64, 0, 100]], frames=40)
    out, _ = simulate(job, plan_of(job, [[0, 1], [1, 2]], [NEVER, 30], [0]))
    assert (out[:30] == job.rest.astype(np.float32)).all()      # at the break frame itself it still hangs
    assert out[30, 2, 2] < 100 and (out[:, :2] == job.rest[:2].astype(np.float32)).all()


def test_split_in_free_fall_follows_the_unsplit_run():
    job = setup([[0, 0, 900], [37, 0, 900]], frames=10)
    whole, _ = simulate(job, plan_of(job, [[0, 1]], [NEVER]))
    split, _ = simulate(job, plan_of(job, [[0, 1]], [5]))
    assert np.abs(whole[5:, :, :3].mean(1) - split[5:, :, :3].mean(1)).max() < 0.05


def test_split_passes_on_spin():
    from bbcore.engine_rapier import RapierEngine
    engine = RapierEngine(EngineSettings(linear_damping=0, angular_damping=0), np.zeros(3), 1 / 960, 0.5)
    at = np.array([[-20, 0, 0, 1, 0, 0, 0], [20, 0, 0, 1, 0, 0, 0]], float)
    for i in range(2):
        engine.add_part(i, [CORNERS * BRICK / 2], [], 2.0, at[i])
    engine.regroup(np.array([0, 0]), np.array([True, True]))
    engine.set_velocity(0, (0, 0, 0), (0, 0, 10))
    engine.step()
    before = [engine.velocity(i) for i in range(2)]
    engine.regroup(np.array([0, 1]), np.array([True, True]))
    for i in range(2):
        linear, spin = engine.velocity(i)
        assert np.allclose(linear, before[i][0], atol=2) and np.allclose(spin, [0, 0, 10], atol=0.1)
        assert np.linalg.norm(linear) == pytest.approx(200, rel=0.01)


def test_a_chunk_that_does_not_change_keeps_its_body():
    """A split elsewhere must not disturb a sleeping pile"""
    from bbcore.engine_rapier import RapierEngine
    engine = RapierEngine(EngineSettings(), np.zeros(3), 1 / 960, 0.5)
    for i in range(3):
        engine.add_part(i, [CORNERS * BRICK], [], 2.0, np.array([100.0 * i, 0, 0, 1, 0, 0, 0]))
    engine.regroup(np.array([0, 1, 1]), np.ones(3, bool))
    first = engine.body_of(0)
    engine.regroup(np.array([0, 1, 2]), np.ones(3, bool))
    assert engine.body_of(0) == first and engine.body_of(1) != engine.body_of(2)


def test_released_support_lets_go_of_what_sleeps_on_it():
    job = setup([[0, 0, 100], [0, 0, 110]], frames=120)
    out, _ = simulate(job, plan_of(job, np.empty((0, 2)), [], [0]))
    assert out[-1, 1, 2] == pytest.approx(109.6, abs=0.2)       # lies on the anchored one
    out, _ = simulate(job, plan_of(job, anchored=[0], until=[90, NEVER]))
    assert out[-1, 0, 2] < 10 and out[-1, 1, 2] < 30


def led(frames, start, step):
    path = np.tile([0, 0, 0, 1.0, 0, 0, 0], (frames, 1))
    path[:, :3] = np.array(start, float) + np.arange(frames)[:, None] * np.array(step, float)
    return path


def test_driven_part_pushes_a_free_one():
    job = setup([[-60, 0, 4.8], [0, 0, 4.8]], frames=30, driven={0: led(30, [-60, 0, 4.8], [2, 0, 0])})
    out, _ = simulate(job, plan_of(job, anchored=[0]))
    assert (out[:, 0] == job.driven[0].astype(np.float32)).all()
    assert out[-1, 1, 0] > 25 and out[-1, 1, 2] < 12


def test_led_ball_pushes_and_arrives_in_time():
    ball = S.Collider(("BALL", np.array([10.0])), led(30, [-60, 0, 10], [2, 0, 0]))
    job = setup([[0, 0, 4.8]], frames=30, colliders=[FLOOR, ball])
    out, _ = simulate(job, plan_of(job))
    assert out[-1, 0, 0] == pytest.approx(-60 + 29 * 2 + 10 + 15.9, abs=1.5)


def test_mesh_collider_holds():
    corner = np.array([[-200, -200, 0], [200, -200, 0], [200, 200, 0], [-200, 200, 0]], float)
    mesh = S.Collider(("MESH", (corner, np.array([[0, 1, 2], [0, 2, 3]]))), np.array([[0, 0, 0, 1, 0, 0, 0]], float))
    job = setup([[0, 0, 40]], frames=72, colliders=[mesh])
    assert simulate(job, plan_of(job))[0][-1, 0, 2] == pytest.approx(4.8, abs=0.2)


def pile():
    rng = np.random.default_rng(3)
    places = np.c_[rng.uniform(-20, 20, (12, 2)), 20 + 14 * np.arange(12)]
    return setup(places, frames=30)


def test_same_job_twice_is_identical():
    job = pile()
    a, b = (simulate(job, plan_of(job))[0] for _ in range(2))
    assert (a == b).all()


def test_cancel_returns_unfinished():
    job = pile()
    out, done = simulate(job, plan_of(job), progress=lambda k, of: k < 10)
    assert not done and len(out) == 10


def test_job_file_round_trip(tmp_path):
    ball = S.Collider(("BALL", np.array([10.0])), led(30, [-60, 0, 10], [2, 0, 0]), 100.0)
    mesh = S.Collider(("MESH", (CORNERS, np.array([[0, 1, 2]]))), np.array([[0, 0, 0, 1, 0, 0, 0]], float))
    job = setup([[-60, 0, 4.8], [0, 0, 4.8]], frames=30, colliders=[FLOOR, ball, mesh],
                driven={0: led(30, [-60, 0, 4.8], [2, 0, 0])}, studs=[np.empty((0, 6), np.float32), STUDS],
                nested=[[0, 1]], cover=[[1, 3, 0]])
    job.pieces[0].append((CORNERS * 3).astype(np.float32))
    plan = plan_of(job, [[0, 1]], [9], [0])
    S.save_job(tmp_path / "job.npz", job, plan, EngineSettings(angular_damping=0.3))
    back, plan2, settings = S.load_job(tmp_path / "job.npz")
    assert settings == EngineSettings(angular_damping=0.3)
    for name, value in vars(plan).items():
        other = getattr(plan2, name)
        assert (value == other).all() if isinstance(value, np.ndarray) else value == other, name
    assert (back.frame_start, back.frame_end, back.fps, back.substeps) == (1, 30, 24.0, 40)
    assert (back.rest == job.rest).all() and (back.mass == job.mass).all() and (back.driven[0] == job.driven[0]).all()
    assert [c.shape[0] for c in back.colliders] == ["BOX", "BALL", "MESH"]
    assert (back.colliders[1].poses == ball.poses).all()
    assert [len(some) for some in back.pieces] == [2, 1]
    for some, then in zip(back.pieces, job.pieces, strict=True):
        assert all((a == b).all() and a.dtype == b.dtype for a, b in zip(some, then, strict=True))
    assert [s.shape for s in back.studs] == [(0, 6), (8, 6)] and (back.studs[1] == STUDS).all()
    for name in ("nested", "colour", "cover", "whole"):
        assert (getattr(back, name) == getattr(job, name)).all(), name
    assert [c.strength for c in back.colliders] == [0, 100, 0]
    assert (back.colliders[2].shape[1][1] == mesh.shape[1][1]).all()


def test_main_writes_progress_and_result(tmp_path):
    job = pile()
    S.save_job(tmp_path / "job.npz", job, plan_of(job), EngineSettings())
    assert S.main([str(tmp_path / name) for name in ("job.npz", "raw.npz", "progress.json")]) == 0
    with open(tmp_path / "progress.json", encoding="utf-8") as handle:
        assert json.load(handle)["state"] == "done"
    assert (S.load_raw(tmp_path / "raw.npz").poses == simulate(job, plan_of(job))[0]).all()


def test_progress_names_the_frames_of_the_scene(tmp_path):
    job = replace(pile(), frame_start=101)
    job = replace(job, frame_end=110)
    S.save_job(tmp_path / "job.npz", job, plan_of(job), EngineSettings())
    assert S.main([str(tmp_path / name) for name in ("job.npz", "raw.npz", "progress.json")]) == 0
    said = json.load(open(tmp_path / "progress.json", encoding="utf-8"))
    assert said["message"] == "Frame 110 of 110" and said["done"] == said["of"] == 10


def test_main_cancels_and_reports_errors(tmp_path):
    job = pile()
    files = [str(tmp_path / name) for name in ("job.npz", "raw.npz", "progress.json")]
    S.save_job(files[0], job, plan_of(job), EngineSettings())
    (tmp_path / "cancel").write_text("")
    assert S.main(files) == 1 and not os.path.exists(files[1])
    assert json.load(open(files[2], encoding="utf-8"))["state"] == "cancelled"
    (tmp_path / "cancel").unlink()
    job.pieces[3] = [np.zeros((4, 3), np.float32)]
    S.save_job(files[0], job, plan_of(job), EngineSettings())
    assert S.main(files) == 2 and not os.path.exists(files[1])
    report = json.load(open(files[2], encoding="utf-8"))
    assert report["state"] == "error" and "3" in report["message"]


STUDS = np.array([[x, y, 4.8, 0, 0, 1] for x in (-12, -4, 4, 12) for y in (-4, 4)], np.float32)


def test_parts_that_sit_in_each_other_do_not_push():
    places = [[0, 0, 0], [0, 0, 7.6]]                           # 2 mm into each other
    for nested, most, least in (([[0, 1]], 1e-3, 0), ([], 99, 1)):
        job = setup(places, frames=20, colliders=[], gravity=0, nested=nested)
        out, _ = simulate(job, plan_of(job))
        way = np.abs(out[-1, :, :3] - job.rest[:, :3]).max()
        assert least <= way <= most


def test_once_apart_they_meet():
    way = np.r_[np.arange(11), np.arange(9, -1, -1)] * 3.5      # 35 mm away along x and back
    path = np.tile([0, 0, 0, 1.0, 0, 0, 0], (21, 1))
    path[:, 0] = way
    job = setup([[0, 0, 0], [0, 0, 7.6]], frames=21, colliders=[], gravity=0, nested=[[0, 1]], driven={0: path})
    out, _ = simulate(job, plan_of(job, anchored=[0]))
    assert np.abs(out[10, 1] - job.rest[1]).max() < 1e-3 and np.abs(out[-1, 1, :3] - job.rest[1, :3]).max() > 1


def test_a_stud_is_solid_once_nothing_covers_it():
    none, cover = np.empty((0, 6), np.float32), [[0, k, 1] for k in range(8)]
    job = setup([[0, 0, 4.8], [0, 0, 14.45]], studs=[STUDS, none], cover=cover)
    out, _ = simulate(job, plan_of(job, anchored=[0]))
    assert abs(out[-1, 1, 2] - 14.45) < 0.1                     # B sits on its studs as on nothing
    path = led(48, [0, 0, 14.45], [20, 0, 0])                   # B goes, C falls on A
    # not quite in line: edge exactly on edge, the engine may throw a part sideways
    for studs, height in ((STUDS, 14.4 + 1.75), (none, 14.4)):
        job = setup([[0, 0, 4.8], [0, 0, 14.45], [1.3, 0.8, 150]], frames=48, studs=[studs, none, none],
                    cover=cover if len(studs) else [], driven={1: path})
        out, _ = simulate(job, plan_of(job, anchored=[0, 1]))
        assert out[-1, 2, 2] == pytest.approx(height, abs=0.2)


def test_a_part_on_its_head_lies_on_its_studs():
    below = STUDS * np.array([1, 1, -1, 1, 1, -1], np.float32)
    job = setup([[0, 0, 30]], frames=72, studs=[below])
    out, _ = simulate(job, plan_of(job))
    assert out[-1, 0, 2] == pytest.approx(4.8 + 1.75, abs=0.2)


def test_a_run_may_start_with_parts_elsewhere():
    """The check of the last frame does: what was covered in the model is open there"""
    none = np.empty((0, 6), np.float32)
    job = setup([[0, 0, 4.8], [60, 0, 4.8], [0, 0, 20]], frames=48, studs=[STUDS, none, none],
                cover=[[0, k, 1] for k in range(8)])
    job.whole[1, :3] = 0, 0, 14.45
    job = replace(job, rest=job.whole + [[0] * 7, [60, 0, -9.65, 0, 0, 0, 0], [0] * 7])
    out, _ = simulate(job, plan_of(job, anchored=[0, 1]))
    assert out[-1, 2, 2] == pytest.approx(14.4 + 1.75, abs=0.2)


def alone(**settings):
    """An engine with one brick in no gravity that moves"""
    from bbcore.engine_rapier import RapierEngine
    engine = RapierEngine(EngineSettings(**settings), np.zeros(3), 1 / 960, 0.5)
    for i in range(2):
        engine.add_part(i, [CORNERS * BRICK], [], 2.0, np.array([100.0 * i, 0, 0, 1, 0, 0, 0]))
    engine.regroup(np.array([0, 1]), np.array([True, True]))
    return engine


def frames_of(engine, velocities):
    for v in velocities:
        engine.set_velocity(0, v, (0, 0, 0))
        for _ in range(40):
            engine.step()
        engine.frame_done()


def test_contacts_are_calm():
    world = alone().world.integration_parameters
    assert world.contact_recycling is False and world.num_solver_iterations == 8


def on_a_slab():
    engine = alone()
    engine.add_collider(0, ("BOX", np.array([300.0, 50, 10])), np.array([0, 0, -14.8, 1, 0, 0, 0]), False)
    return engine


def test_what_goes_to_and_fro_is_braked():
    engine, rock = on_a_slab(), [(20, 0, 0), (-20, 0, 0)] * 3
    frames_of(engine, rock)
    assert engine.braked(0) and not engine.braked(1)            # the other one rests
    assert engine.damping(0) == pytest.approx((100.04, 100.1)) and engine.damping(1) == pytest.approx((0.04, 0.1))
    frames_of(engine, [(20, 0, 0)] * 5)                         # it goes somewhere again
    assert not engine.braked(0) and engine.damping(0) == pytest.approx((0.04, 0.1))
    engine = alone()
    frames_of(engine, rock)                                     # in the air: the top of a throw looks like this
    assert not engine.braked(0)
    engine = on_a_slab()
    frames_of(engine, [(20, 0, 0)] * 6)
    assert not engine.braked(0)
    engine = on_a_slab()
    frames_of(engine, rock)
    engine.regroup(np.array([0, 0]), np.array([True, True]))    # another body now: its past does not count
    frames_of(engine, rock[:2])
    assert not engine.braked(0)


@pytest.mark.parametrize("tilt", [3, 8, 15])
def test_a_round_brick_stops_rocking(tilt):
    """Set down a little askew, a round 1 x 1 rocks and comes to rest; it never gains energy"""
    turn, a = np.arange(24) * np.pi / 12, np.radians(tilt)
    ring = np.stack([3.95 * np.cos(turn), 3.95 * np.sin(turn), np.full(24, 4.73)], 1)
    job = setup([[0, 0, 4.73 * np.cos(a) + 3.95 * np.sin(a)]], frames=96)
    job.pieces[0] = [np.concatenate([ring, ring * [1, 1, -1]])]
    job.rest[0, 3:] = np.cos(a / 2), np.sin(a / 2), 0, 0
    out, _ = simulate(job, plan_of(job))
    assert poses.travel(out[60:].astype(float), np.array([6.2])).max() < 0.01


def pusher(shape, path, strength):
    return S.Collider(shape, np.asarray(path, float), strength)


def test_a_control_pushes_as_hard_as_it_is_strong():
    for strength, far in ((100.0, -60 + 58 + 10 + 15.9), (0.1, 0.0)):        # 0.1 times the weight: less than friction
        ball = pusher(("BALL", np.array([10.0])), led(30, [-60, 0, 10], [2, 0, 0]), strength)
        job = setup([[0, 0, 4.8]], frames=30, colliders=[FLOOR, ball])
        out, _ = simulate(job, plan_of(job))
        assert out[-1, 0, 0] == pytest.approx(far, abs=2 if far else 0.5)


def test_nothing_whirls_for_long():
    engine = alone()
    engine.set_velocity(0, (0, 0, 0), (0, 0, 120))
    engine.step()
    engine.frame_done()
    before = engine.part_poses()
    for _ in range(40):
        engine.step()
    assert 50 < np.degrees(poses.angle(engine.part_poses()[0, None, 3:], before[0, None, 3:]))[0] < 61


def test_what_is_pressed_onto_the_floor_gets_out_of_the_way():
    """A ball that comes level meets a gentle slope: it presses it onto the floor, where friction holds it"""
    ball = pusher(("BALL", np.array([10.0])), led(40, [-40, 0, 14], [2, 0, 0]), 100.0)
    job = setup([[0, 0, 4.8]], frames=40, colliders=[FLOOR, ball])
    slope = (-16, -4.8), (16, -4.8), (16, 6.8)
    job.pieces[0] = [np.array([[x, y, z] for y in (-8, 8) for x, z in slope], np.float32)]
    out = simulate(job, plan_of(job))[0].astype(float)
    inside = []
    for k in range(40):
        rim = np.linspace(job.pieces[0][0][0], job.pieces[0][0][2], 50) * [1, 0, 1]
        at = poses.rotate(out[k, 0, None, 3:], rim) + out[k, 0, :3]
        inside.append(10 - np.linalg.norm(at - ball.poses[k, :3], axis=1).min())
    assert max(inside) < 1.5


def test_a_small_part_hit_at_its_edge_does_not_whirl():
    """More than a third of a turn per frame looks like flicker"""
    ball = pusher(("BALL", np.array([10.0])), led(20, [-40, 11, 100], [20, 0, 0]), 100.0)
    job = setup([[0, 0, 100]], half=np.array([3.9, 15.9, 1.55]), frames=20, colliders=[ball], gravity=-100)
    out = simulate(job, plan_of(job))[0].astype(float)
    assert np.degrees(poses.angle(out[1:, 0, 3:], out[:-1, 0, 3:])).max() < 100 and out[-1, 0, 0] > 20


def test_a_standing_control_carries():
    slab = pusher(("BOX", np.array([50.0, 50, 10])), [[0, 0, -10, 1, 0, 0, 0]], 100.0)
    job = setup([[0, 0, 5]], frames=48, colliders=[slab])
    out, _ = simulate(job, plan_of(job))
    assert 4.8 - 0.4 < out[-1, 0, 2] < 4.8


def test_a_control_that_starts_inside():
    ball = pusher(("BALL", np.array([10.0])), led(20, [0, 0, 4.8], [0, 0, 0.5]), 100.0)
    job = setup([[8, 0, 4.8]], frames=20, colliders=[FLOOR, ball])
    out, _ = simulate(job, plan_of(job, anchored=[0]))
    assert (out[:, 0] == job.rest[0].astype(np.float32)).all()          # what stands is not pushed
    out, _ = simulate(job, plan_of(job))
    assert np.linalg.norm(out[-1, 0, :3] - job.rest[0, :3]) > 2


def test_the_first_step_pushes_already():
    from bbcore.engine_rapier import RapierEngine
    engine = RapierEngine(EngineSettings(push_rate=0.0), np.array([0, 0, -9810.0]), 1 / 960, 0.5)
    engine.add_part(0, [CORNERS * BRICK], [], 2.0, np.array([0, 0, 0, 1.0, 0, 0, 0]))
    at = np.array([-25.0, 0, 0, 1, 0, 0, 0])
    engine.add_collider(0, ("BALL", np.array([10.0])), at, True, 100.0)
    engine.regroup(np.array([0]), np.array([True]))
    engine.step()                                               # finds the contact
    assert abs(engine.velocity(0)[0][0]) < 1
    engine.move_collider(0, at + [0.05, 0, 0, 0, 0, 0, 0])
    engine.step()
    assert engine.velocity(0)[0][0] > 10


def test_a_mesh_cannot_push_with_limited_strength():
    mesh = pusher(("MESH", (CORNERS, np.array([[0, 1, 2]]))), [[0, 0, 0, 1, 0, 0, 0]], 5.0)
    job = setup([[0, 0, 40]], colliders=[mesh])
    with pytest.raises(ValueError, match="mesh"):
        simulate(job, plan_of(job))


def test_the_weight_on_a_standing_part():
    from bbcore.engine_rapier import RapierEngine
    engine = RapierEngine(EngineSettings(can_sleep=False), np.array([0, 0, -9810.0]), 1 / 960, 0.5)
    for i, (x, z, mass) in enumerate(((0, 0, 2.0), (0, 9.6, 1000.0), (100, 0, 2.0))):
        engine.add_part(i, [CORNERS * BRICK], [], mass, np.array([x, 0, z, 1.0, 0, 0, 0]))
    engine.regroup(np.arange(3), np.array([False, True, False]))
    for _ in range(960):
        engine.step()
    force = engine.pressed(0.1)
    assert force[0] == pytest.approx(9.81, abs=1) and force[1] == force[2] == 0
    assert engine.pressed(20.0).max() == 0


def test_a_standing_part_gives_way_under_a_load():
    """A stands, B hangs on it, a block is set down on B"""
    for mass, hold, gives in ((5000.0, 10.0, True), (100.0, 10.0, False), (5000.0, 0.0, False)):
        job = setup([[0, 0, 4.8], [25, 0, 14.5], [25, 0, 24.11]], frames=24)
        job.mass[2] = mass
        breaks = plan_of(job, [[0, 1]], [NEVER], [0])
        breaks = replace(breaks, yields=np.array([False, True, True]), hold_n=hold)
        results = []
        for _ in range(2):
            bonds = Bonds(breaks, 1)
            simulate(job, bonds)
            results.append((bonds.yielded, bonds.opened_at.tolist()))
        assert results[0] == results[1]
        yielded, opened = results[0]
        assert [part for _, part in yielded] == ([1] if gives else [])
        assert opened == ([yielded[0][0]] if gives else [NEVER]) and len(bonds.plan().frames) == 1 + (
            gives and yielded[0][0] > 1)


def test_the_raw_file_carries_the_plan_as_it_happened(tmp_path):
    job = setup([[0, 0, 100], [32, 0, 100], [64, 0, 100]], frames=12)
    breaks = plan_of(job, [[0, 1], [1, 2]], [NEVER, 5], [0])
    bonds = Bonds(breaks, 1)
    out, _ = simulate(job, bonds)
    S.save_raw(tmp_path / "raw.npz", out, 1, bonds)
    raw = S.load_raw(tmp_path / "raw.npz")
    was = chunks.plan(3, breaks.pairs, breaks.frame, breaks.anchored, 1, 12)
    for name in ("frames", "labels", "dynamic"):
        assert (getattr(raw.plan, name) == getattr(was, name)).all()
    assert (raw.poses == out).all() and raw.frame_start == 1
    assert raw.opened_at.tolist() == [NEVER, 5] and raw.yielded.shape == (0, 2)


def test_files_of_another_format_are_outdated(tmp_path):
    with open(tmp_path / "old.npz", "wb") as handle:
        np.savez(handle, poses=np.zeros((2, 1, 7)), frame_start=1, head=json.dumps({"frame_start": 1}))
    for load in (S.load_raw, S.load_job):
        with pytest.raises(S.Outdated):
            load(tmp_path / "old.npz")


def test_a_stranger_meets_a_part_that_sits_in_another():
    """A and B sit in each other and stand, C and D sit in each other and fall on B. With colours C had the one of A,
    which B did not see: C fell through B until it lay on A (Pet Shop, 0.3.6)"""
    places = [[0, 0, 0], [0, 0, 7.6], [1, 0.5, 40], [1, 0.5, 47.6]]
    job = setup(places, colliders=[], nested=[[0, 1], [2, 3]])
    job = replace(job, colour=np.array([0, 1, 0, 1], np.int8))
    out, _ = simulate(job, plan_of(job, pairs=[[2, 3]], frames=[NEVER], anchored=[0, 1]))
    assert abs(out[-1, 2, 2] - (7.6 + 2 * BRICK[2])) < 0.3


def test_the_floor_holds_a_part_whose_partner_is_part_0():
    """An obstacle is no part: the engine's own user_data, 0, must not make it part 0 for the filter"""
    job = setup([[0, 0, 30 + 7.6], [0, 0, 30]], nested=[[0, 1]])
    out, _ = simulate(job, plan_of(job, pairs=[[0, 1]], frames=[NEVER]))
    assert abs(out[-1, 1, 2] - BRICK[2]) < 0.3


def test_an_error_in_the_filter_ends_the_run(monkeypatch):
    from bbcore import engine_rapier

    class Broken(engine_rapier._Partners):
        def filter_contact_pair(self, ctx):
            raise KeyError("no such part")
    monkeypatch.setattr(engine_rapier, "_Partners", Broken)
    job = setup([[0, 0, 0], [0, 0, 7.6]], frames=4, colliders=[], gravity=0, nested=[[0, 1]])
    with pytest.raises(KeyError, match="no such part"):
        simulate(job, plan_of(job))


def test_the_filter_is_asked_only_about_parts_that_can_meet_a_partner():
    """0 and 1 sit in each other and stand, 2 and 3 are one chunk; then 1 is let go, and 0 is led 35 mm away"""
    from bbcore.engine_rapier import RapierEngine
    path = np.tile([0, 0, 0, 1.0, 0, 0, 0], (21, 1))
    path[:, 0] = np.clip(np.arange(21) - 8, 0, 10) * 3.5
    places = [[0, 0, 0], [0, 0, 7.6], [200, 0, 0], [200, 0, 7.6]]
    job = setup(places, frames=21, colliders=[], gravity=0, nested=[[0, 1], [2, 3]], driven={0: path})
    engine = RapierEngine(EngineSettings(), job.gravity, job.time_scale / (job.fps * job.substeps), job.friction)
    plan, seen = plan_of(job, pairs=[[2, 3]], frames=[NEVER], anchored=[0, 1], until=[NEVER, 5, 0, 0]), []
    out, _ = S.run(job, Bonds(plan, job.frame_start), engine,
                   progress=lambda *_: seen.append([engine.asked(part) for part in range(4)]))
    assert seen[0] == [False] * 4                               # both stand, or are one body
    assert seen[6] == [False, True, False, False]               # the body of 0 stayed: asking about 1 is enough
    assert seen[-1] == [False] * 4                              # apart
    assert np.abs(out[8, 1] - job.rest[1]).max() < 1e-3         # let go, 1 was not pushed out of 0
