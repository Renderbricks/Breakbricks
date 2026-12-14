import numpy as np
import pytest
from bbcore import model, pieces

CORNERS = np.array([[x, y, z] for x in (0, 1) for y in (0, 1) for z in (0, 1)], float)
QUADS = np.array([[0, 1, 3, 2], [4, 6, 7, 5], [0, 4, 5, 1], [2, 3, 7, 6], [0, 2, 6, 4], [1, 5, 7, 3]])


def halves(quads):
    return np.concatenate([quads[:, [0, 1, 2]], quads[:, [0, 2, 3]]])


def box(size, at=(0, 0, 0)):
    return CORNERS * size + at, halves(QUADS)


def test_filled_closes_the_hollow_underside():
    """A shell open below: what is closed on four of six sides counts as full"""
    vertices, _ = box((8, 8, 8))
    open_below = halves(QUADS[[0, 1, 3, 4, 5]])                         # without the side at y = 0
    centres, solid, cell = pieces.filled(vertices, open_below)
    assert solid.all() and cell * len(centres) == pytest.approx(512)
    _, shell, _ = pieces.filled(vertices, open_below, closed=7)
    middle = np.abs(centres - 4).max(1) < 2
    assert not shell[middle].any() and shell.any()


def test_triangles_of_a_three_js_face_list():
    """Type 43 = quad + material + vertex uvs + vertex normals; type 0 = a bare triangle"""
    mesh = {"uvs": [[0, 0]], "faces": [43, 1, 2, 3, 4, 9, 0, 0, 0, 0, 5, 5, 5, 5, 0, 6, 7, 8]}
    assert model.triangles(mesh).tolist() == [[1, 2, 3], [1, 3, 4], [6, 7, 8]]
    assert model.triangles({"faces": []}).shape == (0, 3)


@pytest.mark.engine
def test_a_box_is_one_piece_a_little_smaller():
    from bbcore import engine_rapier as engine
    vertices, faces = box((16, 9.6, 8))
    some = pieces.pieces_of(vertices, vertices, faces, engine)
    assert len(some) == 1 and len(some[0]) == 8
    assert np.allclose(some[0].min(0), 0.05, atol=1e-3) and np.allclose(some[0].max(0), [15.95, 9.55, 7.95], atol=1e-3)


@pytest.mark.engine
def test_an_angle_is_two_pieces_that_follow_it():
    from bbcore import engine_rapier as engine
    outline = np.array([[0, 0], [16, 0], [16, 8], [8, 8], [8, 16], [0, 16]], float)
    vertices = np.concatenate([np.c_[outline, np.zeros(6)], np.c_[outline, np.full(6, 8.0)]])
    side = np.array([[i, (i + 1) % 6, (i + 1) % 6 + 6, i + 6] for i in range(6)])
    cap = np.array([[0, 1, 2], [0, 2, 3], [0, 3, 4], [0, 4, 5]])
    faces = np.concatenate([halves(side), cap[:, ::-1], cap + 6])
    some = pieces.decompose(vertices, vertices, faces, engine)
    volume = sum(engine.volume(p) for p in some)
    assert len(some) == 2 and 0.85 * 1536 < volume < 1.02 * 1536


@pytest.mark.engine
def test_round_pieces_keep_few_corners():
    from bbcore import engine_rapier as engine
    turn = np.arange(48) * np.pi / 24
    ring = np.c_[4 * np.cos(turn), np.zeros(48), 4 * np.sin(turn)]
    points = np.concatenate([ring, ring + [0, 8, 0]])
    out = pieces.coarse(points, engine)
    planes = engine.hull(out)[1]
    assert len(out) <= 40
    assert max(np.abs(points - p).max(1).min() for p in out) < 1e-4        # corners of the input, nothing new
    assert (points @ planes[:, :3].T + planes[:, 3]).max() <= 0.151
    few = box((4, 4, 4))[0]
    assert len(pieces.coarse(few, engine)) == 8


@pytest.mark.engine
def test_surface_samples_cover_every_face():
    from bbcore import engine_rapier as engine
    points = pieces.surface_samples([box((10, 10, 10))[0]], engine)
    for axis in range(3):
        for side in (0, 10):
            middle = np.full(3, 5.0)
            middle[axis] = side
            assert np.linalg.norm(points - middle, axis=1).min() < 1.5
    apart = np.linalg.norm(points[:, None] - points[None], axis=2)
    np.fill_diagonal(apart, np.inf)
    assert apart.min(1).max() <= 2.001
    assert pieces.surface_samples([], engine).shape == (0, 3)


@pytest.mark.engine
def test_points_without_volume_are_said():
    from bbcore import engine_rapier as engine
    with pytest.raises(ValueError, match="no volume"):
        engine.hull(np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0], [1, 1, 0]], float))
