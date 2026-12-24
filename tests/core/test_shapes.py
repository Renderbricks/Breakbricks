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


SIDES = np.array([[0, 1, 3], [0, 3, 2], [4, 7, 5], [4, 6, 7], [0, 5, 1], [0, 4, 5], [2, 3, 7], [2, 7, 6], [0, 2, 6],
                  [0, 6, 4], [1, 5, 7], [1, 7, 3]])


def test_distance_to_a_surface_above_a_face_an_edge_a_corner_and_from_inside():
    points = np.array([[5, 5, 12], [13, 14, 5], [13, 14, 22], [5, 5, 7], [5, 5, 10], [90, 0, 0]], float)
    off = shapes.surface_distance(points, box((10, 10, 10))[SIDES], 20)
    assert np.allclose(off[:5], [2, 5, 13, 3, 0]) and np.isinf(off[5])


def test_distance_to_a_surface_is_that_of_every_triangle_alone():
    rng = np.random.default_rng(3)
    corners, points = rng.uniform(0, 30, (40, 1, 3)) + rng.uniform(-4, 4, (40, 3, 3)), rng.uniform(-5, 35, (300, 3))
    alone = np.min([shapes.surface_distance(points, one[None], 99) for one in corners], axis=0)
    assert np.allclose(shapes.surface_distance(points, corners, 99), alone)
    grid = np.array([[a, b, 60 - a - b] for a in range(61) for b in range(61 - a)]) / 60
    dense = np.linalg.norm(points[:, None] - (grid @ corners).reshape(-1, 3)[None], axis=2).min(1)
    assert np.abs(dense - alone).max() < 0.15 and (alone <= dense + 1e-9).all()


def test_touch_tells_a_bar_beside_another_from_one_inside_a_box():
    bar, beside, apart, around = box((1, 1, 10)), box((1, 1, 10), (1.1, 0, 0)), box((1, 1, 10), (3, 0, 0)), box((30, 30, 30), -10)
    parts = [(v, v[SIDES], shapes.along_edges(v, v[SIDES])) for v in (bar, beside, apart, around)]
    score = [shapes.score(parts[0], other, 0.2) for other in parts[1:]]
    gap = [shapes.gap(parts[0], other, 5) for other in parts[1:]]
    assert score == [1.0, 0.0, 0.0] and np.allclose(gap[:2], [0.1, 2.0]) and np.isinf(gap[2])


@pytest.mark.engine
def test_hull_drops_inner_points_and_gives_outward_planes():
    from bbcore import engine_rapier
    points, planes = engine_rapier.hull(np.concatenate([box((10, 10, 10)), [[5, 5, 5]]]))
    assert len(points) == 8 and (points @ planes[:, :3].T + planes[:, 3] < 1e-3).all()
    assert np.allclose(np.linalg.norm(planes[:, :3], axis=1), 1, atol=1e-5)


@pytest.mark.engine
def test_hull_and_volume_stand_corners_that_nearly_coincide():
    from bbcore import engine_rapier
    rng = np.random.default_rng(1)
    corners = np.concatenate([box((10, 4, 2)) + rng.uniform(-1, 1, (8, 3)) * 10.0 ** -k for k in range(3, 9)])
    points, planes = engine_rapier.hull(corners)
    assert (corners @ planes[:, :3].T + planes[:, 3]).max() < 0.1
    assert engine_rapier.volume(corners) == pytest.approx(80, rel=0.01)


def test_the_vertices_of_studs_are_those_every_stud_alone_finds():
    rng = np.random.default_rng(3)
    vertices = rng.uniform((-40, -5, -10), (40, 5, 10), (20000, 3))
    ways = rng.normal(size=(64, 3))
    studs = list(zip(rng.uniform((-40, -5, -10), (40, 5, 10), (64, 3)), ways / np.linalg.norm(ways, axis=1)[:, None],
                     strict=True))
    want = np.zeros(len(vertices), bool)
    for foot, up in studs:
        away = vertices - foot
        height = away @ up
        radius = np.linalg.norm(away - height[:, None] * up, axis=1)
        want |= (radius < shapes.STUD_RADIUS) & (height > 0.05) & (height < shapes.STUD_HEIGHT)
    assert want.any() and (shapes.stud_vertices(vertices, studs) == want).all()
    assert not shapes.stud_vertices(vertices, []).any()


def test_points_along_edges_lie_on_every_long_edge_once():
    v = box((10, 1, 1))
    found = shapes.along_edges(v, v[SIDES], 2)
    assert len(np.unique(found.round(6), axis=0)) == len(found)
    assert {2.0, 4.0, 6.0, 8.0} <= {round(x, 6) for x, y, z in found.tolist() if (y, z) == (0, 0)}
    small = box((1, 1, 1))
    assert len(shapes.along_edges(small, small[SIDES], 2)) == 8
