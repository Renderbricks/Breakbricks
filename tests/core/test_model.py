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


@pytest.mark.models
@pytest.mark.engine
def test_shapes_do_not_overlap_and_loose_parts_are_fastened(galaxy):
    from bbcore import engine_rapier as engine
    found = net.build(galaxy.scene, galaxy.parts, galaxy.table, vendor.load("ldraw_snap").fits)
    s = model.shapes_of(galaxy, engine)
    assert s.left == 0 and (engine.contacts([s.points_of(i) for i in range(s.n)], 0.0)[1] <= 0.021).all()
    assert (s.mass > 0).all() and (s.radius > 0).all()
    brick = galaxy.names.index("3001.json")
    size = np.ptp(s.outer(brick), axis=0)
    assert np.allclose(np.sort(size), [11.5, 15.9, 31.9], atol=0.05)    # the whole brick: 9.6 + stud 1.8 + logo 0.1
    assert 2.0 < s.mass[brick] < 2.4                        # a 2x4 brick weighs 2.18 to 2.3 g
    whole = model.fasten_loose(galaxy, found, engine)
    assert net.components(whole.n_parts, whole.pairs).max() == 0
    helmet, head = galaxy.names.index("3842v1.json"), galaxy.names.index("3626v3uv.json")
    extra = whole.pairs[len(found.pairs):].tolist()
    assert sorted((helmet, head)) in extra and len(extra) == 4


@pytest.mark.models
@pytest.mark.engine
def test_shapes_survive_the_file(galaxy, tmp_path):
    from bbcore import engine_rapier as engine
    s = model.shapes_of(galaxy, engine)
    model.save_shapes(s, tmp_path / "s.npz")
    t = model.load_shapes(tmp_path / "s.npz")
    assert t.n == s.n and t.left == s.left
    for name in ("points", "first", "outer_points", "outer_first", "centre", "mass", "radius", "box_min", "box_max"):
        assert (getattr(s, name) == getattr(t, name)).all()


def test_shapes_go_into_sim_space():
    """Model space is Y up; in sim space the corners stand where the matrix puts them, the rest rotation is none"""
    corners = np.array([[0, 0, 0], [4, 0, 0], [0, 2, 0], [0, 0, 1]], float)
    s = model.Shapes((corners - 1).astype(np.float32), np.array([0, 4]), (2 * corners - 1).astype(np.float32),
                     np.array([0, 4]), np.ones((1, 3)), np.ones(1), np.ones(1), corners.min(0)[None],
                     corners.max(0)[None], 0)
    to_sim = np.array([[1, 0, 0, 10], [0, 0, -1, 20], [0, 1, 0, 30], [0, 0, 0, 1]], float)
    shapes, outer, rest = s.placed(to_sim)
    assert rest.tolist() == [[11, 19, 31, 1, 0, 0, 0]] and shapes[0][0] == "HULL"
    assert np.allclose(shapes[0][1] + rest[0, :3], corners @ to_sim[:3, :3].T + to_sim[:3, 3])
    assert np.allclose(outer[0][1] + rest[0, :3], 2 * corners @ to_sim[:3, :3].T + to_sim[:3, 3])
