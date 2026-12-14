import numpy as np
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
