"""LDraw models came with 0.3.5. What the simulation of a Mecabricks model is fed stays bit for bit that of 0.3.0."""
import os

import bpy
from same import digest
from shot import ball

SAME = {"net.npz": "19602c757582ac1b", "shapes.npz": "c1c8cb82ab973465", "job.npz": "0a7f202cb96c56f5",
        "raw.npz": "57ab74a06ee3809a"}                                  # recorded on 13774a6


def test_the_ball_through_the_galaxy_explorer(case):
    ball(case)
    assert bpy.ops.breakbricks.simulate() == {"FINISHED"}
    assert {name: digest(os.path.join(case.files, name)) for name in SAME} == SAME
