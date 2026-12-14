import os

import local
import numpy as np
import pytest
import vendor
from bbcore import model, net, points


@pytest.fixture(scope="module")
def galaxy():
    path = local.model("10497-Galaxy-Explorer.zmbx")
    table = points.load(os.path.join(local.DATA, "points.json.gz"))
    parts = vendor.load("mb_to_ldraw").read_list(local.DATA)[0]
    return model.read(vendor.load("zmbx").read_scene(path), parts, table)


@pytest.mark.models
def test_a_brick_is_a_body_without_studs(galaxy):
    """3001: 31.92 x 9.6 x 15.92 mm in the file; its studs must not count"""
    i = galaxy.names.index("3001.json")
    size = np.ptp(galaxy.bodies[galaxy.geometry[i]], axis=0)
    assert sorted(size.round(1).tolist()) == [9.6, 15.9, 31.9]


@pytest.mark.models
def test_connection_points_lie_in_their_own_part(galaxy):
    low, high = galaxy.boxes()                              # without studs: 2 mm for them
    owner, start, axis, length = galaxy.points[:4]
    middle = (start + axis * length[:, None] / 2) * net.LDU_TO_MM
    assert ((middle >= low[owner] - 2) & (middle <= high[owner] + 2)).all(1).mean() > 0.99


@pytest.mark.models
def test_studs_stand_on_their_part_once_each(galaxy):
    studs = galaxy.studs[galaxy.geometry[galaxy.names.index("3001.json")]]
    assert studs.shape == (8, 6) and np.allclose(studs[:, 3:], [0, 1, 0])
    top = galaxy.bodies[galaxy.geometry[galaxy.names.index("3001.json")]][:, 1].max()
    assert np.allclose(studs[:, 1], top, atol=0.2)
    step = np.linalg.norm(studs[:, None, :3] - studs[None, :, :3], axis=2) + 99 * np.eye(8)
    assert np.allclose(step.min(1), 8, atol=0.1)
    for s in galaxy.studs:
        assert s.shape[1:] == (6,) and np.allclose(np.linalg.norm(s[:, 3:], axis=1), 1)


@pytest.mark.models
def test_every_geometry_has_its_triangles(galaxy):
    for vertices, triangles in galaxy.faces:
        assert len(triangles) and triangles.min() >= 0 and triangles.max() < len(vertices)
    assert len(galaxy.faces) == len(galaxy.studs) == len(galaxy.bodies)


@pytest.fixture(scope="module")
def shaped(galaxy):
    from bbcore import engine_rapier as engine
    return model.shapes_of(galaxy, engine)


@pytest.mark.models
@pytest.mark.engine
def test_loose_parts_are_fastened(galaxy):
    from bbcore import engine_rapier as engine
    found = net.build(galaxy.scene, galaxy.parts, galaxy.table, vendor.load("ldraw_snap").fits)
    whole = model.fasten_loose(galaxy, found, engine)
    assert net.components(whole.n_parts, whole.pairs).max() == 0
    helmet, head = galaxy.names.index("3842v1.json"), galaxy.names.index("3626v3uv.json")
    extra = whole.pairs[len(found.pairs):].tolist()
    assert sorted((helmet, head)) in extra and len(extra) == 4


@pytest.mark.models
@pytest.mark.engine
def test_parts_are_pieces_that_follow_their_form(galaxy, shaped):
    from bbcore import engine_rapier as engine
    s, brick, angle = shaped, galaxy.names.index("3001.json"), galaxy.names.index("3956.json")
    assert s.n == 254 and np.unique(s.piece_part).tolist() == list(range(254))
    assert len(s.pieces(brick)) == 1 and len(s.pieces(brick)[0]) == 8 and len(s.pieces(angle)) > 1
    assert np.allclose(np.sort(np.ptp(s.pieces(brick)[0], axis=0)), [9.5, 15.8, 31.8], atol=0.05)
    round_one = engine.hull(galaxy.bodies[galaxy.geometry[151]])[0]         # 3062, 72 corners
    assert len(s.pieces(151)) == 1 and len(s.pieces(151)[0]) < 0.7 * len(round_one)
    assert (s.mass > 0).all() and (s.radius > 0).all() and 2.0 < s.mass[brick] < 2.4


@pytest.mark.models
@pytest.mark.engine
def test_gap_and_coarsening_cost_little(galaxy):
    from bbcore import engine_rapier as engine
    from bbcore import pieces
    for body, (vertices, faces) in list(zip(galaxy.bodies, galaxy.faces, strict=True))[::4]:
        before = pieces.decompose(body, vertices, faces, engine)
        after = pieces.pieces_of(body, vertices, faces, engine)
        kept = sum(map(engine.volume, after)) / sum(map(engine.volume, before))
        assert len(after) == len(before) and kept > 0.88, kept      # 0.90 a bar, the thinnest part there is


@pytest.mark.models
@pytest.mark.engine
def test_what_covers_and_what_sits_in_what(galaxy, shaped):
    s = shaped
    assert [81, 82] in s.nested.tolist()                            # the wing plates 3933 reach into each other
    assert s.blind == 0 and (s.colour[np.unique(s.nested)] >= 0).all()
    covered = {(part, stud) for part, stud, _ in s.cover.tolist()}
    assert 0 < len(covered) < len(s.stud)
    for part, stud, other in s.cover.tolist():
        assert stud < len(s.studs(part)) and other != part
    # measured 14.12.2026: 324 pieces, 1,852 studs, 1,257 of them covered, 42 pairs
    for number, then in ((len(s.piece_part), 324), (len(s.stud), 1852), (len(covered), 1257), (len(s.nested), 42)):
        assert number == pytest.approx(then, rel=0.1)


@pytest.mark.models
@pytest.mark.engine
def test_shapes_survive_the_file(shaped, tmp_path):
    model.save_shapes(shaped, tmp_path / "s.npz")
    back = model.load_shapes(tmp_path / "s.npz")
    for name, value in vars(shaped).items():
        other = getattr(back, name)
        assert np.array_equal(other, value) and np.asarray(other).dtype == np.asarray(value).dtype, name


def test_shapes_go_into_sim_space():
    """Model space is Y up; in sim space the corners stand where the matrix puts them, the rest rotation is none"""
    corners = np.array([[0, 0, 0], [4, 0, 0], [0, 2, 0], [0, 0, 1]], float)
    s = model.Shapes(
        np.concatenate([corners - 1, 2 * corners - 1]).astype(np.float32), np.array([0, 4, 8]), np.array([0, 0]),
        np.array([[1, 1, -1, 0, 1, 0]], np.float32), np.array([0]), np.empty((0, 3), int), np.empty((0, 2), int),
        np.array([-1]), 0, np.empty((0, 3)), np.array([0, 0]), np.ones((1, 3)), np.ones(1), np.ones(1),
        corners.min(0)[None], corners.max(0)[None])
    to_sim = np.array([[1, 0, 0, 10], [0, 0, -1, 20], [0, 1, 0, 30], [0, 0, 0, 1]], float)
    parts, studs, rest = s.placed(to_sim)
    assert rest.tolist() == [[11, 19, 31, 1, 0, 0, 0]] and len(parts[0]) == 2
    for piece, size in zip(parts[0], (1, 2), strict=True):
        assert np.allclose(piece + rest[0, :3], size * corners @ to_sim[:3, :3].T + to_sim[:3, 3])
    assert np.allclose(studs[0], [[1, 1, 1, 0, 0, 1]])              # up is up
    assert s.lowest(to_sim).tolist() == pytest.approx([30 - 0.05])
