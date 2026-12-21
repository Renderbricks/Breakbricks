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
    found = ldraw.read(ldraw.load_request(path), TABLE, fits())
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


@STYLES
@pytest.mark.parametrize("how, mm", [({}, 1000), ({"scale": 2.5}, 400), ({"stud_height": 4.3}, 1000),
                                     ({"shrink": (0.97, 0.99, 0.97)}, 1000), ({"scale": 0.02, "place": PLACE}, 50000)])
def test_the_size_of_the_model_is_found(tmp_path, style, how, mm):
    found, linked = read(tmp_path, style, **how)
    assert found.ldu_from == "connections" and found.mm_per_unit == pytest.approx(mm, rel=1e-6)
    assert len(linked.pairs) == 9 and (linked.reason == 0).sum() == 8
    assert found.stretched == [8] and found.mirrored == 1
    low, high = found.model.boxes()
    tall = 2 * (24 + how.get("stud_height", 4)) * how.get("shrink", (1, 1))[1]      # nobody knows its studs: they stay
    assert np.ptp([low[8, 1], high[8, 1]]) == pytest.approx(0.4 * tall, rel=1e-3)


@STYLES
def test_without_a_stud_aside_the_meshes_tell_the_size(tmp_path, style):
    tower = [("3003.dat", wall.at(0, 0), ()), ("3001.dat", wall.at(0, -24), ()), ("3020.dat", wall.at(0, -32), ())]
    found, linked = read(tmp_path, style, scale=2.5, only=tower)
    assert found.ldu_from == "meshes" and found.mm_per_unit == pytest.approx(400, rel=0.01) and len(linked.pairs) == 2
    alike = [("3003.dat", wall.at(0, -24 * k), ()) for k in range(3)]
    found, linked = read(tmp_path, style, only=alike)
    assert found.ldu_from == "real size" and len(linked.pairs) == 2


@pytest.mark.engine
def test_parts_that_do_not_lie_in_ldraws_frame_are_refused(tmp_path):
    given, turn = wall.request("ref", TABLE, extras=False), turned(about=(1, 0, 0), angle=np.pi / 2)
    given["meshes"] = [(v @ turn[:3, :3].T, t) for v, t in given["meshes"]]
    given["world"] = given["world"] @ np.linalg.inv(turn)
    files = [str(tmp_path / "request.npz"), str(tmp_path), str(tmp_path / "progress.json")]
    ldraw.save_request(files[0], **given)
    assert prepare.main(files) == 2
    assert "LDraw's own frame" in json.load(open(files[2], encoding="utf-8"))["message"]


@pytest.mark.engine
def test_the_whole_wall_with_parts_nobody_knows(tmp_path):
    files = [str(tmp_path / "request.npz"), str(tmp_path), str(tmp_path / "progress.json")]
    for style, parts, fastened in (("ref", 11, 3), ("name", 10, 2)):
        ldraw.save_request(files[0], **wall.request(style, TABLE))
        assert prepare.main(files) == 0
        info = json.load(open(tmp_path / "model.json", encoding="utf-8"))
        assert (info["parts"], info["with_data"], info["connections"]) == (parts, 8, 9)
        assert (info["fastened"], info["groups"], info["mirrored"], info["stretched"]) == (fastened, 1, 1, [8])


def test_a_heavy_mesh_loses_its_studs_and_nothing_else():
    across = np.arange(-188, 189, 8.0)
    studs = [((x, 0, z), (0, -1, 0)) for x in across for z in across]
    known = [points.PartPoint((x / 0.4, 0, z / 0.4), up, 4, ("SNAP_CYL", "M", frozenset({("R", 6.0)}), ""), "SNAP_CYL",
                              "M") for (x, _, z), up in studs]
    vertices, triangles = wall.mesh("plate", {"plate": known}, sides=32)
    assert len(vertices) > ldraw.HEAVY
    body, light, left = ldraw.body_of(vertices * 0.4, triangles, studs)
    assert len(light) == 8 + 2 * 32 * len(studs)       # the tops go, the sides of a stud reach down to the plate
    assert np.allclose(np.ptp(body, axis=0), (384, 3.2, 384)) and left.max() < len(light) and len(left) < len(triangles)
    vertices, triangles = wall.mesh("plate", {"plate": known[:100]}, sides=32)
    body, same, _ = ldraw.body_of(vertices * 0.4, triangles, studs)
    assert len(same) == len(vertices) < ldraw.HEAVY and len(body) == 8 + 32 * 100      # below that size all stays


def test_what_is_flat_gets_a_box():
    flat = np.array([[0, 0, 0], [8, 0, 0], [8, 0, 8], [0, 0, 8]], float)
    body, vertices, triangles = ldraw.body_of(flat, np.array([[0, 1, 2], [0, 2, 3]]), [])
    assert np.allclose(np.ptp(body, axis=0), [8, ldraw.THIN, 8]) and len(triangles) == 12 and len(vertices) == 8


def test_a_model_scaled_unevenly_is_refused(tmp_path):
    given = wall.request("name", TABLE, extras=False)
    uneven = np.diag([1, 1, 1.2, 1])
    given["world"], given["root"] = uneven @ given["world"], uneven @ given["root"]
    path = str(tmp_path / "request.npz")
    ldraw.save_request(path, **given)
    with pytest.raises(prepare.PrepareError, match="same on all three axes"):
        prepare.prepare_ldraw(ldraw.load_request(path), None)


@STYLES
@pytest.mark.parametrize("scale", [0.1, 1, 10])
@pytest.mark.parametrize("only", [
    [("3003.dat", wall.at(0, 0), ()), ("3003.dat", wall.at(0, -24), ())],
    [("3001.dat", wall.at(0, 0), ()), ("3020.dat", wall.at(20, -8), ())],
    [("3001.dat", wall.at(0, 0), ()), ("3001.dat", wall.at(40, -24), ()), ("3003.dat", wall.at(-20, -24), ())]])
def test_two_or_three_parts_are_enough_to_tell_the_size(tmp_path, style, scale, only):
    found, linked = read(tmp_path, style, scale=scale, only=only)
    assert found.mm_per_unit == pytest.approx(1000 / scale, rel=0.01) and len(linked.pairs) == len(only) - 1
