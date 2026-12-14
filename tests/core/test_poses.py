import math

import numpy as np
from bbcore import poses


def turn(angle, x=0.0):
    return [x, 0, 0, math.cos(angle / 2), 0, 0, math.sin(angle / 2)]


def test_travel_counts_rotation_by_radius():
    p = np.array([[turn(0)], [turn(math.pi / 2)]], np.float32)
    assert np.allclose(poses.travel(p, np.array([10.0])), 15.708, atol=1e-3)


def test_travel_ignores_quaternion_sign():
    p = np.array([[turn(0.3)], [[0, 0, 0] + [-v for v in turn(0.3)[3:]]]], np.float32)
    assert poses.travel(p, np.array([10.0]))[0, 0] < 1e-2


def test_travel_of_identical_poses_is_zero():
    p = np.repeat(np.array([[turn(1.234, 5.6)]], np.float32), 3, axis=0)
    assert (poses.travel(p, np.array([100.0])) == 0).all()


def test_inherit_adds_spin():
    v = poses.inherit(np.array([5.0, 0, 0]), np.array([0, 0, 2.0]), np.zeros(3), np.array([[10.0, 0, 0]]))
    assert np.allclose(v, [[5, 20, 0]])


def test_compose_and_relative_are_inverse():
    rng = np.random.default_rng(1)
    a, b = (np.concatenate([rng.normal(size=(20, 3)), poses.unit(rng.normal(size=(20, 4)))], 1) for _ in range(2))
    assert np.allclose(poses.matrices(poses.compose(a, b)), poses.matrices(a) @ poses.matrices(b))
    assert np.allclose(poses.matrices(poses.compose(a, poses.relative(a, b))), poses.matrices(b))


def test_from_matrices_round_trip():
    rng = np.random.default_rng(2)
    p = np.concatenate([rng.normal(size=(50, 3)), poses.unit(rng.normal(size=(50, 4)))], 1)
    assert np.allclose(poses.matrices(poses.from_matrices(poses.matrices(p))), poses.matrices(p), atol=1e-6)


def test_from_matrices_keeps_quaternion_sign():
    m = poses.matrices(np.array([turn(2 * math.pi * k / 40) for k in range(81)]))
    q = poses.from_matrices(m)[:, 3:]
    assert ((q[1:] * q[:-1]).sum(1) > 0).all()


def test_blend_takes_the_shorter_arc():
    a, b = np.array(turn(0.0)), np.array(turn(1.0, 10.0))
    b[3:] *= -1
    assert np.allclose(poses.matrices(poses.blend(a, b, 0.5)), poses.matrices(np.array(turn(0.5, 5.0))), atol=1e-6)
