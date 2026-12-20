"""What the engine tells about knocks, and whole simulations in which chunks break on impact."""
from dataclasses import replace

import numpy as np
import pytest
import test_simulate as T
from bbcore import load as L
from bbcore import simulate as S
from bbcore.bonds import Bonds
from bbcore.constants import KIND, NEVER, EngineSettings

pytestmark = pytest.mark.engine
STUD, OTHER = KIND.index("stud"), KIND.index("other")


def engine_with(places, labels, mass=2.2, turn=(1.0, 0, 0, 0), floor=True, studs=()):
    from bbcore.engine_rapier import RapierEngine
    engine = RapierEngine(EngineSettings(can_sleep=False), np.array([0, 0, -9810.0]), 1 / 960, 0.5)
    for part, at in enumerate(places):
        engine.add_part(part, [T.CORNERS * T.BRICK], np.array(studs).reshape(-1, 6), mass,
                        np.array([*at, *turn], float))
    if floor:
        engine.add_collider(0, T.FLOOR.shape, T.FLOOR.poses[0], False)
    engine.listen(0.001)
    engine.regroup(np.array(labels), np.ones(len(places), bool))
    return engine


def total(engine):
    knocks = engine.knocks()
    force, torque = engine.loads(knocks)
    return knocks, force, torque


def test_a_chunk_at_rest_is_carried_by_its_weight():
    engine = engine_with([[0, 0, 4.8], [0, 0, 14.4]], [0, 0])
    for _ in range(960):
        engine.step()
        knocks, force, torque = total(engine)
    assert {knock[0] for knock in knocks} == {0}                        # only the lower part touches the floor
    assert force.sum(0) == pytest.approx([0, 0, 2 * 2.2 * 9.81e-3], abs=1e-3)
    assert np.abs(torque.sum(0)).max() < 0.05
    assert sum(knock[1] for knock in knocks) >= np.linalg.norm(force.sum(0)) - 1e-6


def test_loads_come_in_the_frame_of_the_part():
    """The same chunk lying on its side: its parts feel the floor along their own x, not along z"""
    half = np.sqrt(0.5)
    engine = engine_with([[0, 0, 16], [-9.6, 0, 16]], [0, 0], turn=(half, 0, -half, 0))
    for _ in range(960):
        engine.step()
        _, force, _ = total(engine)
    assert force.sum(0) == pytest.approx([2 * 2.2 * 9.81e-3, 0, 0], abs=1e-3)


def test_the_floor_under_a_stud_is_told_at_the_right_place():
    """A brick on its head stands on one stud that is off its middle: the torque is arm times force"""
    stud = [[12, 4, 4.8, 0, 0, 1]]
    engine = engine_with([[0, 0, 6.5], [0, 0, 16.1]], [0, 0], turn=(0.0, 1, 0, 0), studs=stud)
    for _ in range(40):
        engine.step()
        knocks, force, torque = total(engine)
        if knocks:
            break
    assert force[:, 2].max() < 0                                        # from its own top downwards
    assert torque[0, 0] / force[0, 2] == pytest.approx(4, abs=2.6) and -torque[0, 1] / force[0, 2] == pytest.approx(
        12, abs=2.6)


def test_nothing_is_told_in_flight_nor_of_single_parts():
    engine = engine_with([[0, 0, 300], [0, 0, 309.6], [60, 0, 4.8]], [0, 0, 1])
    for _ in range(40):
        engine.step()
        assert engine.knocks() == []


def test_the_knocks_of_a_landing_stop_the_fall():
    """Force times time is mass times speed"""
    engine = engine_with([[0, 0, 104.8], [0, 0, 114.4]], [0, 0])
    sum_ = 0.0
    for _ in range(240):                                                # 143 ms of fall, then it lies
        engine.step()
        sum_ += total(engine)[1][:, 2].sum() / 960
    assert sum_ == pytest.approx(4.4e-6 * 9810 * 240 / 960, rel=0.01)   # all the gravity of that time


@pytest.mark.parametrize("shape", ["mesh", "hull", "ball"])
def test_every_kind_of_obstacle_knocks(shape):
    """A floor from a collider collection counts like the built-in one"""
    engine = engine_with([[0, 0, 104.8], [0, 0, 114.4]], [0, 0], floor=False)
    square = np.array([[-500.0, -500, 0], [500, -500, 0], [500, 500, 0], [-500, 500, 0]])
    made = {"mesh": ("MESH", (square, np.array([[0, 1, 2], [0, 2, 3]]))),
            "hull": ("HULL", np.concatenate([square, square - [0, 0, 100]])), "ball": ("BALL", np.array([300.0]))}
    low = -300.0 if shape == "ball" else 0.0
    engine.add_collider(0, made[shape], np.array([0, 0, low, 1, 0, 0, 0]), False)
    sum_ = 0.0
    for _ in range(170):
        engine.step()
        sum_ += total(engine)[1][:, 2].sum() / 960
    left = engine.velocity(0)[0][2]
    assert sum_ == pytest.approx(4.4e-6 * (9810 * 170 / 960 + left), rel=0.01)


@pytest.mark.parametrize("seed", range(5))
def test_the_knocks_of_a_tumbling_landing_do_too(seed):
    """Rapier solves at most four points of a contact and leaves an old impulse in the fifth: that one must not count"""
    from bbcore import poses as P
    turn = P.unit(np.random.default_rng(seed).normal(size=(1, 4)))[0]
    engine = engine_with([[0, 0, 60], [0, 0, 60] + P.rotate(turn[None], np.array([[0, 0, 9.6]]))[0]], [0, 0], turn=turn)
    sum_ = np.zeros(3)
    for _ in range(300):
        engine.step()
        knocks, force, _ = total(engine)
        pose = engine.part_poses()[[knock[0] for knock in knocks], 3:]
        sum_ += P.rotate(pose, force).sum(0) / 960
    left = engine.velocity(0)[0][2]
    assert sum_[2] == pytest.approx(4.4e-6 * (9810 * 300 / 960 + left), rel=0.01)


@pytest.mark.parametrize("touched", [False, True])
def test_a_piece_that_was_not_knocked_flies_on(touched):
    """The knock stops the whole chunk; what comes off without having been touched keeps the speed from before"""
    engine = engine_with([[0, 0, 300], [0, 0, 309.6]], [0, 0], floor=False)
    engine.set_velocity(0, [0, 0, -1000.0], [0, 0, 0])
    engine.step()
    engine.set_velocity(0, [0, 0, 0], [0, 0, 0])                        # as if a knock had stopped it
    engine.regroup(np.array([0, 1]), np.ones(2, bool), np.array([True, touched]))
    assert engine.velocity(0)[0][2] == pytest.approx(0, abs=1)
    assert engine.velocity(1)[0][2] == pytest.approx(0 if touched else -1000, abs=1)


def test_a_pushing_control_is_not_a_knock():
    from bbcore.engine_rapier import RapierEngine
    engine = RapierEngine(EngineSettings(), np.array([0, 0, -9810.0]), 1 / 960, 0.5)
    for part, z in enumerate((0, 9.6)):
        engine.add_part(part, [T.CORNERS * T.BRICK], [], 2.2, np.array([0, 0, z, 1.0, 0, 0, 0]))
    engine.add_collider(0, ("BOX", np.array([10.0, 30, 200])), np.array([-40.0, 0, 0, 1, 0, 0, 0]), True, 100.0)
    engine.listen(0.001)
    engine.regroup(np.zeros(2, int), np.ones(2, bool))
    for k in range(100):
        engine.move_collider(0, np.array([-40.0 + k, 0, 0, 1, 0, 0, 0]))
        engine.step()
        assert engine.knocks() == []
    assert engine.part_poses()[0, 0] > 10


# -- whole simulations --------------------------------------------------------------------------------------------
def tower(height=100.0, side=False, kind=STUD, frames=12, count=8.0):
    """Two bricks on each other, held by one connection, in the air"""
    job = T.setup([[0, 0, 0], [0, 0, 9.6]], frames=frames)
    joints = L.Joints(np.array([[0, 1]]), np.array([kind], np.uint8), np.array([count]), np.array([[0, 0, 4.8]]),
                      np.array([[0, 0, 1.0 if kind == STUD else 0]]), job.rest[:, :3].copy(), job.mass * 1e-6,
                      np.full(2, (4 * T.BRICK ** 2).sum() / 18), np.full(2, np.linalg.norm(T.BRICK)))
    rest = job.rest.copy()
    if side:
        half = np.sqrt(0.5)
        rest[:, 3:] = half, 0, half, 0
        rest[:, :3] = [[0, 0, height + 16], [9.6, 0, height + 16]]
    else:
        rest[:, 2] += height + 4.8
    return replace(job, rest=rest, joints=joints)


def drop(job, share, firm=False):
    """share: what it holds, in standard knocks"""
    breaks = replace(T.plan_of(job, [[0, 1]], [NEVER]), impact_n=share * L.standards(job.joints)[0],
                     firm=np.array([firm]))
    bonds = Bonds(breaks, 1)
    poses, _ = T.simulate(job, bonds)
    return bonds, poses


def test_a_tower_that_lands_on_its_side_breaks_when_it_holds_little():
    weak, strong = drop(tower(side=True), 0.01)[0], drop(tower(side=True), 100)[0]
    assert weak.on_impact.all() and weak.opened_at.tolist() == [4]      # 143 ms of fall: between frames 4 and 5
    assert not strong.on_impact.any() and strong.opened_at.tolist() == [NEVER]


def test_a_tower_that_lands_upright_only_presses_its_studs_together():
    assert not drop(tower(), 8 / np.sqrt(32))[0].on_impact.any()


def test_hold_means_hold():
    assert not drop(tower(side=True), 0.01, firm=True)[0].on_impact.any()


def test_listening_alone_changes_no_pose():
    """With connections that hold everything the result is the one without impact, bit for bit"""
    job = tower(side=True)
    assert (drop(job, 1e9)[1] == drop(job, 0)[1]).all()
    assert (T.simulate(replace(job, joints=None), T.plan_of(job, [[0, 1]], [NEVER]))[0] == drop(job, 0)[1]).all()


def test_the_same_drop_breaks_the_same_way_twice():
    job = tower(side=True)
    (a, x), (b, y) = drop(job, 0.01), drop(job, 0.01)
    assert (x == y).all() and (a.opened_at == b.opened_at).all()


def test_files_carry_the_impact(tmp_path):
    job = tower(side=True)
    job = replace(job, joints=replace(job.joints, least=np.array([0.0005])))
    breaks = replace(T.plan_of(job, [[0, 1]], [NEVER]), impact_n=0.001)
    S.save_job(tmp_path / "job.npz", job, breaks, EngineSettings())
    back, breaks2, _ = S.load_job(tmp_path / "job.npz")
    assert breaks2.impact_n == 0.001
    for name, value in vars(job.joints).items():
        assert (getattr(back.joints, name) == value).all(), name
    assert S.main([str(tmp_path / name) for name in ("job.npz", "raw.npz", "progress.json")]) == 0
    assert S.load_raw(tmp_path / "raw.npz").on_impact.tolist() == [True]
    S.save_job(tmp_path / "job.npz", replace(job, joints=None), replace(breaks, impact_n=0.0), EngineSettings())
    assert S.load_job(tmp_path / "job.npz")[0].joints is None
