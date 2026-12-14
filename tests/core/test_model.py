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
@pytest.mark.engine
def test_shapes_do_not_overlap_and_loose_parts_are_fastened(galaxy):
    from bbcore import engine_rapier as engine
    found = net.build(galaxy.scene, galaxy.parts, galaxy.table, vendor.load("ldraw_snap").fits)
    s = model.shapes_of(galaxy, engine)
    assert s.left == 0 and (engine.contacts([s.points_of(i) for i in range(s.n)], 0.0)[1] <= 0.021).all()
    assert (s.mass > 0).all() and (s.radius > 0).all()
    brick = galaxy.names.index("3001.json")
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
    for name in ("points", "first", "centre", "mass", "radius", "box_min", "box_max"):
        assert (getattr(s, name) == getattr(t, name)).all()
