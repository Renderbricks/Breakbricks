import json
import os

import numpy as np
import pytest
from bbcore import chunks, poses
from bbcore import simulate as S
from bbcore.bonds import Bonds, known
from bbcore.constants import NEVER, EngineSettings

pytestmark = pytest.mark.engine
CORNERS = np.array([[x, y, z] for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)], float)
BRICK = np.array([15.9, 7.9, 4.8])
FLOOR = S.Collider(("BOX", np.array([2000.0, 2000.0, 500.0])), np.array([[0, 0, -500, 1, 0, 0, 0]], float))


def setup(places, half=BRICK, frames=24, colliders=(FLOOR,), gravity=-9810.0, driven=None, substeps=40, outer=None):
    n = len(places)
    rest = np.tile([0, 0, 0, 1.0, 0, 0, 0], (n, 1))
    rest[:, :3] = places
    return S.Setup(1, frames, 24.0, substeps, 1.0, np.array([0, 0, gravity]), 0.5, rest,
                   [("HULL", CORNERS * half)] * n, outer, np.full(n, 2.2), list(colliders), dict(driven or {}))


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
        engine.add_part(i, ("HULL", CORNERS * BRICK / 2), 2.0, at[i])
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
        engine.add_part(i, ("HULL", CORNERS * BRICK), 2.0, np.array([100.0 * i, 0, 0, 1, 0, 0, 0]))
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
    assert np.allclose(out[:, 0], job.driven[0].astype(np.float32))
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
    ball = S.Collider(("BALL", np.array([10.0])), led(30, [-60, 0, 10], [2, 0, 0]))
    mesh = S.Collider(("MESH", (CORNERS, np.array([[0, 1, 2]]))), np.array([[0, 0, 0, 1, 0, 0, 0]], float))
    job = setup([[-60, 0, 4.8], [0, 0, 4.8]], frames=30, colliders=[FLOOR, ball, mesh],
                driven={0: led(30, [-60, 0, 4.8], [2, 0, 0])})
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
    assert (back.colliders[1].poses == ball.poses).all() and (back.shapes[1][1] == job.shapes[1][1]).all()
    assert back.outer is None
    S.save_job(tmp_path / "job.npz", S.Setup(**{**vars(job), "outer": job.shapes[::-1]}), plan, EngineSettings())
    assert (S.load_job(tmp_path / "job.npz")[0].outer[0][1] == job.shapes[1][1]).all()
    assert (back.colliders[2].shape[1][1] == mesh.shape[1][1]).all()


def test_main_writes_progress_and_result(tmp_path):
    job = pile()
    S.save_job(tmp_path / "job.npz", job, plan_of(job), EngineSettings())
    assert S.main([str(tmp_path / name) for name in ("job.npz", "raw.npz", "progress.json")]) == 0
    with open(tmp_path / "progress.json", encoding="utf-8") as handle:
        assert json.load(handle)["state"] == "done"
    assert (S.load_raw(tmp_path / "raw.npz").poses == simulate(job, plan_of(job))[0]).all()


def test_main_cancels_and_reports_errors(tmp_path):
    job = pile()
    files = [str(tmp_path / name) for name in ("job.npz", "raw.npz", "progress.json")]
    S.save_job(files[0], job, plan_of(job), EngineSettings())
    (tmp_path / "cancel").write_text("")
    assert S.main(files) == 1 and not os.path.exists(files[1])
    assert json.load(open(files[2], encoding="utf-8"))["state"] == "cancelled"
    (tmp_path / "cancel").unlink()
    job.shapes[3] = ("HULL", np.zeros((4, 3)))
    S.save_job(files[0], job, plan_of(job), EngineSettings())
    assert S.main(files) == 2 and not os.path.exists(files[1])
    report = json.load(open(files[2], encoding="utf-8"))
    assert report["state"] == "error" and "3" in report["message"]


def test_obstacles_meet_the_whole_part_other_parts_its_body():
    """Studs sit inside the part above, so parts meet without them; on the floor they must not sink in"""
    studded = CORNERS * BRICK
    studded[CORNERS[:, 2] < 0, 2] -= 2                          # studs below: the part lies on its head
    job = setup([[0, 0, 30], [0, 0, 60]], frames=72, outer=[("HULL", studded)] * 2)
    out, _ = simulate(job, plan_of(job))
    assert out[-1, 0, 2] == pytest.approx(6.8, abs=0.1) and out[-1, 1, 2] - out[-1, 0, 2] == pytest.approx(9.6, abs=0.1)
    ball = S.Collider(("BALL", np.array([10.0])), led(30, [0, 0, -60], [0, 0, 2]))
    job = setup([[0, 0, 4.8]], frames=30, colliders=[ball], gravity=0, outer=[("HULL", studded)])
    assert simulate(job, plan_of(job))[0][-1, 0, 2] == pytest.approx(-60 + 58 + 10 + 6.8, abs=0.5)


def test_a_hand_animated_part_meets_its_neighbours_as_a_part():
    """Whole shapes of neighbours overlap (a stud in the part above): between parts that must not count"""
    tall = CORNERS * (BRICK + [0, 0, 2])
    job = setup([[0, 0, 0], [0, 0, 9.7]], frames=20, colliders=[], gravity=0, outer=[("HULL", tall)] * 2,
                driven={0: led(20, [0, 0, 0], [0, 0, 0])})
    out, _ = simulate(job, plan_of(job, anchored=[0]))
    assert np.abs(out[-1, 1, :3] - [0, 0, 9.7]).max() < 1e-3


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
