import json
import os
import time
import warnings

import local
import numpy as np
import pytest
import vendor
from bbcore import net, points
from bbcore.constants import KIND

M = ("c", "M", (("R", 6.0),), "")
F = ("c", "F", (("R", 6.0),), "")


def fits(a, b):
    return {a[1], b[1]} == {"M", "F"}


def rows(*segments, kinds=None):
    """segments: (part, start, axis, length, connector)"""
    part, start, axis, length, connector = zip(*segments, strict=True)
    return net.link_rows(np.array(part), np.array(start, float), np.array(axis, float), np.array(length, float),
                         list(connector), list(kinds or ["SNAP_CYL"] * len(part)), fits)


UP = (0, 1, 0)


def test_coaxial_overlap_links():
    pairs, kind, count, position, _way = rows((0, (0, 0, 0), UP, 4, M), (1, (0, 2, 0), UP, 4, F))
    assert pairs.tolist() == [[0, 1]] and KIND[kind[0]] == "stud" and count.tolist() == [1]
    assert np.allclose(position, [[0, 3, 0]])


def test_opposite_axes_link():
    pairs, _kind, _count, position, _way = rows((1, (0, 0, 0), UP, 4, M), (0, (0, 6, 0), (0, -1, 0), 4, F))
    assert pairs.tolist() == [[0, 1]] and np.allclose(position, [[0, 3, 0]])


def test_lateral_offset_2_does_not_link():
    assert len(rows((0, (0, 0, 0), UP, 4, M), (1, (2, 0, 0), UP, 4, F))[0]) == 0


def test_overlap_half_ldu_does_not_link():
    assert len(rows((0, (0, 0, 0), UP, 4, M), (1, (0, 3.5, 0), UP, 4, F))[0]) == 0


def test_ten_degrees_does_not_link():
    tilted = (0, np.cos(np.radians(10)), np.sin(np.radians(10)))
    assert len(rows((0, (0, 0, 0), UP, 4, M), (1, (0, 0, 0), tilted, 4, F))[0]) == 0


def test_same_part_and_same_gender_do_not_link():
    assert len(rows((0, (0, 0, 0), UP, 4, M), (0, (0, 0, 0), UP, 4, F))[0]) == 0
    assert len(rows((0, (0, 0, 0), UP, 4, M), (1, (0, 0, 0), UP, 4, M))[0]) == 0


def test_two_studs_are_one_row_with_count_two():
    pairs, _kind, count, position, _way = rows((0, (0, 0, 0), UP, 4, M), (0, (20, 0, 0), UP, 4, M),
                                         (1, (0, 0, 0), UP, 4, F), (1, (20, 0, 0), UP, 4, F))
    assert pairs.tolist() == [[0, 1]] and count.tolist() == [2] and np.allclose(position, [[10, 2, 0]])


def test_clip_and_hinge_labels():
    _p, kind, _c, _x, _w = rows((0, (0, 0, 0), UP, 8, M), (1, (0, 0, 0), UP, 8, F), kinds=["SNAP_CYL", "SNAP_CLP"])
    assert KIND[kind[0]] == "clip"
    _p, kind, _c, _x, _w = rows((0, (0, 0, 0), UP, 8, M), (1, (0, 0, 0), UP, 8, F), kinds=["SNAP_FGR", "SNAP_FGR"])
    assert KIND[kind[0]] == "hinge"


def bricks(lower, upper, studs=((0, 0, 0),)):
    """Two bricks on each other in LDU (Y down): the studs of the lower one point up into the tubes of the upper one"""
    up = (0, -1, 0)
    return rows(*[(lower, at, up, 4, M) for at in studs], *[(upper, at, up, 20, F) for at in studs])


def test_way_points_to_where_the_second_part_comes_off():
    assert np.allclose(bricks(0, 1)[4], [[0, -1, 0]])                    # the upper brick is the second part: up
    assert np.allclose(bricks(1, 0)[4], [[0, 1, 0]])                     # the lower one is: down
    assert np.allclose(bricks(0, 1, [(x * 20, 0, 0) for x in range(8)])[4], [[0, -1, 0]])


def test_opposite_studs_have_no_common_way():
    way = rows((0, (0, 0, 0), UP, 4, M), (1, (0, 0, 0), UP, 4, F),
               (0, (20, 4, 0), (0, -1, 0), 4, M), (1, (20, 4, 0), (0, -1, 0), 4, F))[4]
    assert np.allclose(way, 0)


def test_way_is_turned_into_model_space_like_the_positions():
    """A stud row of a model: way and the step from part to part agree after LDraw's Y down is gone"""
    segments = (np.array([0, 1]), np.zeros((2, 3)), np.array([[0, -1.0, 0]] * 2), np.array([4.0, 20.0]), [M, F],
                ["SNAP_CYL"] * 2)
    found = net.linked(2, segments, np.zeros(2, np.uint8), fits)
    assert np.allclose(found.way, [[0, 1, 0]]) and np.allclose(found.position, [[0, 0.8, 0]])


def test_far_away_cells_do_not_meet():
    """Cells are hashed: points a hash period apart must not become neighbours"""
    rng = np.random.default_rng(3)
    a = rng.uniform(-5000, 5000, (400, 3))
    found = net.near_pairs(a, 60.0)
    d = np.linalg.norm(a[:, None] - a[None], axis=-1)
    want = {(i, j) for i, j in zip(*np.nonzero(d <= 60.0), strict=True) if i < j}
    assert {tuple(p) for p in found.tolist()} == want and len(found) == len(want)


def test_fasten_joins_only_separate_groups():
    pairs = np.array([[0, 1]])
    touch = np.array([[0, 1], [1, 2], [0, 2]])
    assert net.fasten(3, pairs, touch, np.array([9.0, 5.0, 1.0])).tolist() == [1]


def test_fasten_leaves_big_groups_apart_when_told():
    """Two assemblies that only stand beside each other are not glued together: only small groups are fastened"""
    pairs = np.array([[0, 1], [1, 2], [2, 3], [4, 5], [5, 6], [6, 7]])
    touch = np.array([[3, 4], [3, 8]])
    assert net.fasten(9, pairs, touch, np.array([9.0, 1.0]), largest=2).tolist() == [1]


def test_touching_tolerance():
    low = np.array([[0, 0, 0], [10.05, 0, 0]], float)
    high = low + 10
    assert len(net.touching(low, high, 0.1)[0]) == 1 and len(net.touching(low, high, 0.01)[0]) == 0


def test_with_fastened_and_round_trip(tmp_path):
    a = net.Net(3, np.array([[0, 1]], np.int32), np.array([0], np.uint8), np.array([2], np.uint16),
                np.zeros((1, 3), np.float32), np.array([[0, 1, 0]], np.float32), np.zeros(3, np.uint8))
    b = net.with_fastened(a, np.array([[1, 2]]), np.array([[1.0, 2, 3]]))
    assert b.pairs.tolist() == [[0, 1], [1, 2]] and KIND[b.kind[1]] == "fastened" and b.count.tolist() == [2, 1]
    assert b.way.tolist() == [[0, 1, 0], [0, 0, 0]]                      # a fastened row comes off any way
    net.save(b, tmp_path / "n.npz")
    c = net.load(tmp_path / "n.npz")
    for name in ("pairs", "kind", "count", "position", "way", "reason"):
        assert (getattr(c, name) == getattr(b, name)).all()
    assert c.n_parts == 3


RUN = os.path.join(local.MAIN, "_CLAUDE_", "runs", "261213_mb_connections", "results.jsonl")


@pytest.mark.models
def test_measured_models_reproduce():
    if not os.path.exists(RUN):
        pytest.skip("no stored connection run")
    with open(RUN, encoding="utf-8") as handle:
        stored = [json.loads(line) for line in handle]
    parts = vendor.load("mb_to_ldraw").read_list(local.DATA)[0]
    table = points.load(os.path.join(local.DATA, "points.json.gz"))
    tested, missing = 0, []
    for want in stored:
        try:
            path = local.model(want["model"])
        except pytest.skip.Exception:
            missing.append(want["model"])
            continue
        start = time.process_time()
        scene = vendor.load("zmbx").read_scene(path)
        found = net.build(scene, parts, table, vendor.load("ldraw_snap").fits)
        seconds = time.process_time() - start
        groups = np.bincount(net.components(found.n_parts, found.pairs))
        linked = len(np.unique(found.pairs))
        got = (found.n_parts, int((found.reason == 0).sum()), linked, len(np.unique(found.pairs, axis=0)),
               int(groups.max()), int((groups > 1).sum()))
        assert got == tuple(want[k] for k in ("parts", "with_data", "linked", "pairs", "biggest", "groups")), want["model"]
        assert seconds < max(10, 3 * want["s"]), f"{want['model']}: {seconds:.1f} s, stored {want['s']}"
        tested += 1
    assert tested, "none of the stored models was found"
    if missing:
        warnings.warn(f"not tested, the file is missing: {', '.join(missing)}", stacklevel=1)


@pytest.mark.models
def test_studs_point_from_the_lower_to_the_upper_part():
    """In a real model, whichever way its parts are turned: the way leads from the first part to the second"""
    from bbcore import model
    galaxy = model.read(vendor.load("zmbx").read_scene(local.model("10497-Galaxy-Explorer.zmbx")),
                        vendor.load("mb_to_ldraw").read_list(local.DATA)[0],
                        points.load(os.path.join(local.DATA, "points.json.gz")))
    found = net.build(galaxy.scene, galaxy.parts, galaxy.table, vendor.load("ldraw_snap").fits)
    centre = model.shapes_of(galaxy, pytest.importorskip("bbcore.engine_rapier")).centre
    stud = found.kind == KIND.index("stud")
    step = centre[found.pairs[stud, 1]] - centre[found.pairs[stud, 0]]
    assert stud.sum() > 300 and ((step * found.way[stud]).sum(1) > 0).mean() >= 0.95
