import json
import os

import numpy as np
import pytest
import wall
from bbcore import ldraw, model, net, points, prepare
from bbcore.constants import KIND
from test_prepare import turned

STYLES = pytest.mark.parametrize("style", ["ref", "name"])
TABLE = points.load(os.path.join(prepare.DATA, "points.json.gz"))
PLACE = turned(1, 2, 3, angle=np.radians(30))


def fits():
    import vendor
    return vendor.load("ldraw_snap").fits


def read(tmp_path, style, **how):
    """(ldraw.Read, net.Net) of the wall, by way of the file"""
    path = str(tmp_path / "request.npz")
    ldraw.save_request(path, **wall.request(style, TABLE, **how))
    found = ldraw.read(ldraw.load_request(path), TABLE)
    return found, net.linked(found.model.n, found.model.points, found.model.reason, fits())


@pytest.mark.parametrize("ref, name, part", [
    ("3020.dat", "x", "3020.dat"), ("", "00002_3020.dat", "3020.dat"), ("", "3020.dat.001", "3020.dat"),
    (None, "3020.DAT", "3020.dat"), ("", "00005_10182 - ls51.dat", "10182 - ls51.dat"),
    ("10218 - rigidHoseD9.ldr", "x", "10218 - rigidhosed9.ldr"), ("", "Cube", ""), ("", "part.001", ""), (7, "Cube", ""),
    ("S\\3001S01.DAT", "x", "s/3001s01.dat")])
def test_the_part_file_of_an_object(ref, name, part):
    assert ldraw.part_name(ref, name) == part


@STYLES
def test_the_wall_is_connected_wherever_it_stands(tmp_path, style):
    found, linked = read(tmp_path, style, extras=False)
    assert found.model.n == 7 and found.mm_per_unit == pytest.approx(1000)
    assert len(linked.pairs) == 8 and {KIND[k] for k in linked.kind} == {"stud"}
    assert net.components(7, linked.pairs).max() == 0
    moved, there = read(tmp_path, style, extras=False, place=PLACE)
    assert (there.pairs == linked.pairs).all()
    for at, rows in ((found, linked), (moved, there)):
        at.world = rows.position @ at.model_to_world[:3, :3].T + at.model_to_world[:3, 3]
    assert np.allclose(found.world @ PLACE[:3, :3].T + PLACE[:3, 3], moved.world, atol=1e-5)
    assert (linked.way[:, 1] > 0.99).sum() + (linked.way[:, 1] < -0.99).sum() == 8       # Y is up in model space


@STYLES
@pytest.mark.engine
def test_prepare_the_wall(tmp_path, style):
    files = [str(tmp_path / "request.npz"), str(tmp_path), str(tmp_path / "progress.json")]
    ldraw.save_request(files[0], **wall.request(style, TABLE, place=turned(1, 2, 3), extras=False))
    assert prepare.main(files) == 0
    info = json.load(open(tmp_path / "model.json", encoding="utf-8"))
    assert info["kind"] == "ldraw"
    assert (info["parts"], info["with_data"], info["connections"], info["groups"]) == (7, 7, 8, 1)
    assert (info["pieces"], info["studs"], info["fastened"], info["loose"], info["moved"]) == (7, 48, 0, [], [])
    shapes = model.load_shapes(tmp_path / "shapes.npz")
    for i, (name, m, _) in enumerate(wall.parts(style, False)):
        w, h, d = wall.SIZE[name]
        x, y = m[:2, 3]
        low, high = 0.4 * np.array([x - w / 2, -y - h, -d / 2]), 0.4 * np.array([x + w / 2, -y, d / 2])
        corners = np.concatenate(shapes.pieces(i)) + shapes.centre[i]
        assert (corners > low - 0.1).all() and (corners < high + 0.1).all()
        assert np.abs(corners.min(0) - low).max() < 0.2 and np.abs(corners.max(0) - high).max() < 0.2
