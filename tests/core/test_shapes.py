import numpy as np
import pytest
from bbcore import shapes

CORNERS = np.array([[x, y, z] for x in (0, 1) for y in (0, 1) for z in (0, 1)], float)


def box(size, at=(0, 0, 0)):
    return CORNERS * size + at


def test_clip_cuts_a_box_at_the_plane():
    out = shapes.clip(box((10, 10, 10)), np.array([1.0, 0, 0]), 4.0)
    assert np.allclose(out.min(0), 0) and np.allclose(out.max(0), [4, 10, 10])


def test_clip_leaves_what_lies_inside_and_refuses_slivers():
    b = box((10, 10, 10))
    assert shapes.clip(b, np.array([1.0, 0, 0]), 20.0) is b
    assert shapes.clip(b, np.array([1.0, 0, 0]), 0.05) is None


def test_shrink_by_the_gap_on_every_side():
    out = shapes.shrink(box((10, 4, 2)), 0.05)
    assert np.allclose(out.min(0), 0.05) and np.allclose(out.max(0), [9.95, 3.95, 1.95])


def test_shrink_never_turns_a_thin_part_inside_out():
    out = shapes.shrink(box((10, 4, 0.05)), 0.05)
    assert out[:, 2].max() > out[:, 2].min()


def test_strip_studs_takes_the_stud_and_leaves_the_body():
    a = np.linspace(0, 2 * np.pi, 12, endpoint=False)
    stud = np.array([[2.4 * np.cos(t) + 4, y, 2.4 * np.sin(t) + 4] for t in a for y in (3.2, 4.9)])
    out = shapes.strip_studs(np.concatenate([box((8, 3.2, 8)), stud]), [((4, 3.2, 4), (0, 1, 0))])
    assert out[:, 1].max() <= 3.21 and np.allclose(out.max(0)[[0, 2]], 8)


def test_strip_studs_keeps_a_part_that_would_vanish():
    stud_only = np.array([[np.cos(t), y, np.sin(t)] for t in range(6) for y in (0.5, 1.5)])
    assert len(shapes.strip_studs(stud_only, [((0, 0, 0), (0, 1, 0))])) == len(stud_only)


def walls(low, high):
    """Planes of an axis-aligned box"""
    eye = np.eye(3)
    return np.concatenate([np.c_[eye, -np.asarray(high, float)], np.c_[-eye, np.asarray(low, float)]])


def test_touch_score_tells_a_bar_in_a_clip_from_two_bars_side_by_side():
    bar, ring, other = box((1, 1, 10)), box((0.5, 0.5, 3), (0.2, 0.2, 2)), box((1, 1, 10), (2, 0, 0))
    planes = [walls(p.min(0), p.max(0)) for p in (bar, ring, other)]
    assert shapes.touch_score([bar, ring, other], planes, [[0, 1], [0, 2]], 0.1).tolist() == [1.0, 0.0]


@pytest.mark.engine
def test_hull_drops_inner_points_and_gives_outward_planes():
    from bbcore import engine_rapier
    points, planes = engine_rapier.hull(np.concatenate([box((10, 10, 10)), [[5, 5, 5]]]))
    assert len(points) == 8 and (points @ planes[:, :3].T + planes[:, 3] < 1e-3).all()
    assert np.allclose(np.linalg.norm(planes[:, :3], axis=1), 1, atol=1e-5)


@pytest.mark.engine
def test_separate_leaves_no_overlap_and_costs_little():
    from bbcore import engine_rapier
    hulls = [box((40, 10, 3.2)), box((40, 10, 3.2), (36, 0, 0)), box((10, 10, 10), (100, 0, 0))]
    out, cuts, left = shapes.separate(hulls, engine_rapier.contacts, engine_rapier.hull)
    assert len(cuts) == 1 and left == 0 and out[2] is hulls[2]
    assert out[0][:, 0].max() < out[1][:, 0].min()                   # cut across the length, not the thin height
    assert np.ptp(out[0][:, 2]) == pytest.approx(3.2) and out[0][:, 0].max() > 37
    assert hulls[0][:, 0].max() == 40                               # the input is not touched
