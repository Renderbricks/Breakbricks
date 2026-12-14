from dataclasses import replace

import numpy as np
from bbcore import schedule
from bbcore.constants import NEVER
from bbcore.schedule import Volume, apply_overrides, release_frames

YES = np.ones(1, bool)


def moving(x, size=(1, 1, 1), shape="SPHERE", **more):
    """A volume whose centre is at x[k] in frame 1 + k"""
    world = np.tile(np.eye(4), (len(x), 1, 1))
    world[:, :3, :3] = np.diag(size)
    world[:, 0, 3] = x
    return Volume(shape, world, **{"delay": 0, "spread": 0, "seed": 0, **more})


def at(x, y=0, z=0):
    return np.array([[x, y, z]], float)


def walk(radius=5, **more):
    return moving(np.arange(1, 31), (radius,) * 3, **more)


def test_release_at_first_touch():
    assert release_frames(at(10.3), YES, [walk()], 1).tolist() == [6]


def test_untouched_and_unbreakable_are_never():
    assert release_frames(at(10.3, 50), YES, [walk()], 1).tolist() == [NEVER]
    assert release_frames(at(10.3), np.zeros(1, bool), [walk()], 1).tolist() == [NEVER]


def test_touch_on_first_frame_gives_frame_start():
    assert release_frames(at(1), YES, [walk()], 1).tolist() == [1]


def test_frame_start_is_added():
    assert release_frames(at(10.3), YES, [walk()], 101).tolist() == [106]


def test_fast_volume_does_not_tunnel():
    assert release_frames(at(14.5), YES, [moving(10.0 * np.arange(1, 4))], 1).tolist() == [2]


def test_box_volume_and_non_uniform_scale():
    box = moving([0.0, 0.0], (10, 2, 1), "BOX")
    found = release_frames(np.array([[9.5, 1.5, 0.5], [9.5, 2.5, 0.5], [10.5, 0, 0]]), np.ones(3, bool), [box], 1)
    assert found.tolist() == [1, NEVER, NEVER]
    ball = moving([0.0, 0.0], (10, 2, 1))
    assert release_frames(np.array([[9.5, 1.5, 0.5], [9.5, 0, 0]]), np.ones(2, bool), [ball], 1).tolist() == [NEVER, 1]


def test_volume_scaled_to_nothing_touches_nothing():
    assert release_frames(at(0), YES, [moving([0.0, 0.0], (0, 0, 0))], 1).tolist() == [NEVER]


def test_delay_and_spread_repeat():
    assert release_frames(at(10.3), YES, [walk(delay=3)], 1).tolist() == [9]
    many = np.repeat(at(10.3), 200, axis=0)
    a, b = (release_frames(many, np.ones(200, bool), [walk(delay=3, spread=4, seed=7)], 1) for _ in range(2))
    assert (a == b).all() and a.min() == 9 and a.max() == 13


def test_the_earliest_volume_wins():
    assert release_frames(at(10.3), YES, [walk(delay=8), walk()], 1).tolist() == [6]


def test_override_beats_volume():
    pairs = np.array([[0, 1], [0, 1], [1, 2]])
    assert apply_overrides(np.array([5, 6, 7]), pairs, {(0, 1): NEVER}).tolist() == [NEVER, NEVER, 7]
    assert apply_overrides(np.array([5, 6, 7]), pairs, {(1, 0): 3}).tolist() == [3, 3, 7]


def test_a_fast_volume_misses_nothing_on_its_way():
    """At any speed and any place between two frames"""
    places = np.stack([np.linspace(11, 29, 400), np.zeros(400), np.zeros(400)], 1)
    for size, shape in (((0.1, 5, 5), "BOX"), ((0.5, 0.5, 0.5), "SPHERE")):
        found = release_frames(places, np.ones(400, bool), [moving([10.0, 20.0, 30.0], size, shape)], 1)
        assert (found == np.where(places[:, 0] <= 20 + size[0], 2, 3)).all(), shape


def test_a_fast_volume_does_not_reach_beside_its_way():
    found = release_frames(np.array([[15, 5.1, 0], [15, 4.9, 0], [36, 0, 0]], float), np.ones(3, bool),
                           [moving([10.0, 30.0], (5, 5, 5))], 1)
    assert found.tolist() == [NEVER, 2, NEVER]


def test_a_turning_blade_misses_nothing():
    """A thin blade, 200 mm long, turns by 60 degrees within a frame"""
    angle = np.radians([0, 60])
    world = np.tile(np.eye(4), (2, 1, 1))
    world[:, 0, 0], world[:, 1, 0], world[:, 0, 1], world[:, 1, 1] = (np.cos(angle), np.sin(angle), -np.sin(angle),
                                                                     np.cos(angle))
    world[:, :3, :3] = world[:, :3, :3] @ np.diag([100, 1, 10])
    at_angle = np.radians(np.linspace(1, 59, 200))
    places = np.stack([60 * np.cos(at_angle), 60 * np.sin(at_angle), 0 * at_angle], 1)
    assert (release_frames(places, np.ones(200, bool), [Volume("BOX", world)], 1) < NEVER).all()


def flying(radius, frames=40, **more):
    world = np.tile(np.diag([radius, radius, radius, 1.0]), (frames, 1, 1))
    world[:, 0, 3] = -20 + 2.0 * np.arange(frames)
    return schedule.Volume("SPHERE", world, push=True, **more)


def test_what_a_pushing_control_hits():
    samples, first = np.array([[20.0, 0, 0], [24, 0, 0], [20, 90, 0]]), np.array([0, 2, 3])
    centre, radius = np.array([[22.0, 0, 0], [20, 90, 0]]), np.array([3.0, 1.0])
    for volume, want in ((flying(10), 16), (flying(10, delay=3), 19), (flying(0.8), 20),
                         (replace(flying(10), push=False), NEVER), (flying(10, spread=9, seed=4), 16)):
        assert schedule.hit_frames(samples, first, centre, radius, [volume], 1).tolist() == [want, NEVER]
    assert (schedule.release_frames(samples, np.ones(3, bool), [flying(10)], 1) == NEVER).all()


def test_a_hit_opens_what_holds_the_unit():
    pairs, never = np.array([[0, 1], [1, 2], [2, 3]]), np.full(3, NEVER)
    hit, firm = np.array([NEVER, 16, NEVER, NEVER]), np.zeros(3, bool)
    units = np.array([0, 0, 1, 2])
    assert schedule.break_frames(pairs, never, hit, units, firm).tolist() == [NEVER, 16, NEVER]
    assert schedule.break_frames(pairs, never, hit, np.arange(4), firm).tolist() == [16, 16, NEVER]
    assert schedule.break_frames(pairs, np.array([5, NEVER, NEVER]), hit, units, firm).tolist() == [5, 16, NEVER]
    assert schedule.break_frames(pairs, never, hit, units, np.array([0, 1, 0], bool)).tolist() == [NEVER] * 3


def test_a_hit_on_what_cannot_leave_opens_nothing():
    """Part 1 is anchored, 2 hangs on it for ever: hit, they hold; 0 and 3 stay on them"""
    pairs, never, firm = np.array([[0, 1], [1, 2], [2, 3]]), np.full(3, NEVER), np.array([0, 1, 0], bool)
    units, held = np.array([0, 1, 1, 2]), np.array([0, 1, 0, 0], bool)
    for hit in ([NEVER, 16, NEVER, NEVER], [NEVER, NEVER, 16, NEVER]):
        assert schedule.break_frames(pairs, never, np.array(hit), units, firm, held).tolist() == [NEVER] * 3
    hit = np.array([NEVER, 16, NEVER, 20])
    assert schedule.break_frames(pairs, never, hit, units, firm, held).tolist() == [NEVER, NEVER, 20]


def test_nothing_is_hit_before_the_start():
    samples, centre = np.array([[0.0, 0, 0]]), np.zeros((1, 3))
    inside = replace(flying(10), world=np.tile(np.diag([10.0, 10, 10, 1]), (5, 1, 1)))
    assert schedule.hit_frames(samples, np.array([0, 1]), centre, np.ones(1), [inside], 7).tolist() == [7]
