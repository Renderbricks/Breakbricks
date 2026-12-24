"""LDraw models came with 0.3.5. What the simulation of a Mecabricks model is fed stays bit for bit that of 0.3.0.
Its result changed with 0.3.7: the contact filter per pair (engine_rapier._Partners) takes the run another way from
frame 23 on, with no stranger in another and nothing worse in the acceptance numbers
(_CLAUDE_/runs/261222_pet_037/galaxy). 0.3.9 changed the number of the format in both files, every array in them is the same."""
import os

import bpy
from same import digest
from shot import ball

SAME = {"net.npz": "19602c757582ac1b", "shapes.npz": "c1c8cb82ab973465", "job.npz": "9ed5d2121d4ae1ee",
        "raw.npz": "d681afbdbb2aa801"}          # recorded on 13774a6, job.npz and raw.npz with format 4 (0.3.9)


def test_the_ball_through_the_galaxy_explorer(case):
    ball(case)
    assert bpy.ops.breakbricks.simulate() == {"FINISHED"}
    assert {name: digest(os.path.join(case.files, name)) for name in SAME} == SAME
