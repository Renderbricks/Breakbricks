"""LDraw models came with 0.3.5. What Prepare finds for a Mecabricks model stays bit for bit what 0.3.0 found."""
import numpy as np
import pytest
from bbcore import prepare
from same import digest
from test_prepare import galaxy, scene_of, turned

# recorded on 13774a6 with the numpy of .venv; Blender's rounds the shapes differently (tests/blender/test_same_as_030.py)
NET, SHAPES = "19602c757582ac1b", "b869e82b0669f1fb"


@pytest.mark.models
@pytest.mark.engine
def test_the_galaxy_explorer_gets_the_same_net_and_shapes(tmp_path):
    path, m = galaxy()
    _, world = scene_of(m, 0.001, turned(1, 0, 0, angle=0.3))
    request = str(tmp_path / "request.npz")
    prepare.save_request(request, path, world, np.arange(len(m)), by_name=True)
    assert prepare.main([request, str(tmp_path), str(tmp_path / "progress.json")]) == 0
    assert (digest(tmp_path / "net.npz"), digest(tmp_path / "shapes.npz")) == (NET, SHAPES)
