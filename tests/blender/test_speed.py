"""The time limits on a large model. Minutes, so only on request: set BREAKBRICKS_SLOW."""
import os
import time

import bpy
import local
import pytest
from conftest import FIXTURES, open_copy
from shot import ball


@pytest.mark.skipif(not os.environ.get("BREAKBRICKS_SLOW"), reason="set BREAKBRICKS_SLOW to run it")
def test_jetfire_within_a_quarter_of_an_hour(tmp_path):
    path = os.path.join(FIXTURES, f"jetfire_{bpy.app.version[0]}.{bpy.app.version[1]}.blend")
    if not os.path.exists(path):
        pytest.skip(f"no {path}: tools/make_fixture.py")
    case = open_copy(path, tmp_path)
    case.settings.zmbx_path = local.model("Jetfire_TotemofDave.zmbx")
    start = time.time()
    assert bpy.ops.breakbricks.prepare() == {"FINISHED"}
    prepared = time.time() - start
    ball(case, radius=0.08)
    bpy.context.scene.frame_end = 250
    start = time.time()
    assert bpy.ops.breakbricks.simulate() == {"FINISHED"}
    seconds = time.time() - start
    print(f"\nSPEED {len(case.parts)} parts: Prepare {prepared:.0f} s, Simulate {seconds:.0f} s, {case.settings.result}")
    assert seconds < 900
