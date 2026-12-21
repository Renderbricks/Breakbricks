"""An LDraw model from the scene to keys and back, with parts below nested Empties and below other parts."""
import json

import bpy
import ldraw_fixture
import numpy as np
import pytest
from shot import drain

from breakbricks.bl import bake, scene

STYLES = pytest.mark.parametrize("style", ["ref", "name"])


def prepared_wall(style, folder, **how):
    empty = ldraw_fixture.build(style, str(folder), **how)
    bpy.context.view_layer.objects.active = next(ob for ob in empty.children_recursive if ob.type == "MESH")
    assert bpy.ops.breakbricks.prepare() == {"FINISHED"}
    return empty


@STYLES
def test_the_wall_is_prepared_without_a_file(tmp_path, style):
    empty = prepared_wall(style, tmp_path, extras=False)
    found = json.loads(empty.breakbricks.summary)
    assert (found["kind"], found["parts"], found["connections"], found["groups"]) == ("ldraw", 7, 8, 1)
    assert scene.kind_of(empty) == "ldraw" and scene.load(empty).net.n_parts == 7
    assert sorted(ob["bb_ordinal"] for ob in bpy.data.objects if "bb_ordinal" in ob) == list(range(7))


@STYLES
@pytest.mark.parametrize("joined", [False, True])
def test_every_part_goes_where_it_should_whatever_it_hangs_below(tmp_path, style, joined):
    empty = prepared_wall(style, tmp_path, extras=False, joined=joined)
    prepared = scene.load(empty)
    before = {ob.name: np.array(ob.matrix_world) for ob in prepared.objects}
    basis = {ob.name: ob.matrix_basis.copy() for ob in prepared.objects}
    poses = np.repeat(bake.rest_pose(prepared, np.float32)[None], 6, 0)
    carrier, _ = bake.carriers(prepared)
    assert (carrier >= 0).sum() == (2 if joined else 0)
    # everything but one carried part moves; the part that stands is held in place against what it hangs below
    still = int(np.flatnonzero(carrier >= 0)[-1]) if joined else 0
    for n in range(7):
        if n != still:
            poses[2:, n, 2] += 10 + n
            poses[2:, n, 3:] = np.sqrt(0.5), 0, 0, np.sqrt(0.5)
    report = drain(bake.write(prepared, poses, 1))
    assert report.written == (7 if joined else 6)
    want = bake.world_of(prepared, poses, np.arange(7))
    for frame in (1, 2, 3, 6):
        bpy.context.scene.frame_set(frame)
        for n, ob in enumerate(prepared.objects):
            now = np.array(ob.matrix_world)
            assert np.abs(now[:3, 3] - want[frame - 1, n][:3, 3]).max() < 1e-5
            assert np.abs(now[:3, :3] - want[frame - 1, n][:3, :3]).max() < 1e-5 * np.abs(now[:3, :3]).max()
    assert bake.restore(empty) == report.written
    bpy.context.view_layer.update()
    assert all(ob.matrix_basis == basis[ob.name] for ob in prepared.objects)
    assert all(np.allclose(ob.matrix_world, before[ob.name], atol=1e-6) for ob in prepared.objects)
