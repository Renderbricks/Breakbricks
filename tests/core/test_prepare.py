import json
import os

import local
import numpy as np
import pytest
from bbcore import model, net, poses, prepare

TURN = np.array([[1, 0, 0, 0], [0, 0, -1, 0], [0, 1, 0, 0], [0, 0, 0, 1]], float)       # Y up -> Z up


def turned(x=0, y=0, z=0, about=(0, 0, 1), angle=0.0):
    q = np.r_[np.cos(angle / 2), np.sin(angle / 2) * np.array(about, float)]
    return poses.matrices(np.r_[x, y, z, q][None])[0]


def file_matrices(n=20):
    rng = np.random.default_rng(5)
    q = poses.unit(rng.normal(size=(n, 4)))
    return poses.matrices(np.c_[rng.uniform(-200, 200, (n, 3)), q])


def scene_of(matrices, scale=0.001, place=None):
    """Where Blender would have the parts"""
    empty = (np.eye(4) if place is None else place) @ np.diag([scale, scale, scale, 1]) @ TURN
    return empty, empty @ matrices


def test_the_place_of_the_model_is_found_whatever_it_is():
    m = file_matrices()
    for scale, place in ((0.001, None), (1.0, None), (0.0025, turned(3, 4, 5, angle=0.7))):
        empty, world = scene_of(m, scale, place)
        s = prepare.standing(world.astype(np.float32), np.arange(20), m)
        assert np.allclose(s.model_to_world, empty, atol=1e-5 * scale + 1e-5) and s.mm_per_unit == pytest.approx(1 / scale)
        assert (s.matrix == m).all() and not s.moved.any()


def test_a_moved_part_counts_where_it_stands():
    m = file_matrices()
    _, world = scene_of(m)
    world[7] = turned(0.04, 0, 0) @ world[7]
    s = prepare.standing(world, np.arange(20), m)
    assert np.flatnonzero(s.moved).tolist() == [7] and (s.matrix[[0, 8]] == m[[0, 8]]).all()
    assert np.allclose(s.matrix[7][:3, 3] - m[7][:3, 3], [40, 0, 0], atol=1e-3)


def test_deleted_and_duplicated_parts():
    m = file_matrices()
    _, world = scene_of(m)
    ordinal = np.r_[0, np.arange(2, 20), 5]
    world = world[ordinal]
    world[-1] = turned(0, 0, 0.1) @ world[-1]
    s = prepare.standing(world, ordinal, m)
    assert len(s.matrix) == 20 and np.flatnonzero(s.moved).tolist() == [19]


def test_another_file_is_refused():
    with pytest.raises(prepare.PrepareError, match="does not match"):
        prepare.standing(scene_of(file_matrices())[1], np.arange(20), file_matrices(21)[1:])
    with pytest.raises(prepare.PrepareError, match="does not match"):
        prepare.standing(scene_of(file_matrices())[1], np.arange(20) + 5, file_matrices())


def test_stretched_or_mirrored_model_is_refused():
    m = file_matrices()
    for stretch in ([0.001, 0.001, 0.002, 1], [-0.001, 0.001, 0.001, 1]):
        with pytest.raises(prepare.PrepareError, match="scale"):
            prepare.standing(np.diag(stretch) @ TURN @ m, np.arange(20), m)


def galaxy():
    import vendor
    path = local.model("10497-Galaxy-Explorer.zmbx")
    m = np.array([p["matrix"] for p in vendor.load("zmbx").read_scene(path)["parts"]], float).reshape(-1, 4, 4)
    return path, m


@pytest.mark.models
@pytest.mark.engine
def test_prepare_the_galaxy_explorer(tmp_path):
    path, m = galaxy()
    empty, world = scene_of(m, 0.001, turned(1, 0, 0, angle=0.3))
    files = [str(tmp_path / name) for name in ("request.npz", "progress.json")]
    prepare.save_request(files[0], path, world, np.arange(len(m)), by_name=True)
    assert prepare.main([files[0], str(tmp_path), files[1]]) == 0
    info = json.load(open(tmp_path / "model.json", encoding="utf-8"))
    assert (info["parts"], info["with_data"], info["fastened"], info["groups"], info["moved"]) == (254, 253, 4, 1, [])
    assert len(info["loose"]) == 4 and info["mm_per_unit"] == pytest.approx(1000)
    assert np.allclose(info["model_to_world"], empty, atol=1e-5)
    n, s = net.load(tmp_path / "net.npz"), model.load_shapes(tmp_path / "shapes.npz")
    assert n.n_parts == s.n == 254 and len(info["sha256"]) == 64


@pytest.mark.models
def test_wrong_count_and_missing_file_are_said(tmp_path):
    path, m = galaxy()
    _, world = scene_of(m[:-1])
    request, progress = str(tmp_path / "request.npz"), str(tmp_path / "progress.json")
    for file, words in ((path, ("254 parts", "253")), (path + "x", ("10497-Galaxy-Explorer.zmbxx",))):
        prepare.save_request(request, file, world, np.arange(253), by_name=True)
        assert prepare.main([request, str(tmp_path), progress]) == 2
        message = json.load(open(progress, encoding="utf-8"))["message"]
        assert all(word in message for word in words), message
        assert not os.path.exists(tmp_path / "net.npz")
