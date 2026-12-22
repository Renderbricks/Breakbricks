"""LDraw models came with 0.3.5. What the simulation of a Mecabricks model is fed stays bit for bit that of 0.3.0.
Its result changed with 0.3.7: the contact filter per pair (engine_rapier._Partners) takes the run another way from
frame 23 on, with no stranger in another and nothing worse in the acceptance numbers
(_CLAUDE_/runs/261222_pet_037/galaxy)."""
import os

import bpy
from same import digest
from shot import ball

SAME = {"net.npz": "19602c757582ac1b", "shapes.npz": "c1c8cb82ab973465", "job.npz": "0a7f202cb96c56f5",
        "raw.npz": "84bf8049593a5899"}          # recorded on 13774a6, raw.npz on build-0.3.7 (948ff1e)


def test_the_ball_through_the_galaxy_explorer(case):
    ball(case)
    assert bpy.ops.breakbricks.simulate() == {"FINISHED"}
    assert {name: digest(os.path.join(case.files, name)) for name in SAME} == SAME
