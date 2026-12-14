"""What the simulation loop needs from a physics engine. engine_rapier.py is the one that is shipped; another engine
only has to offer these calls. Lengths in mm, masses in g, poses x y z qw qx qy qz."""
from typing import Protocol

import numpy as np

# ("HULL", (k, 3) points) | ("BOX", (3,) half extents) | ("BALL", (1,) radius) | ("MESH", ((k, 3) points, (m, 3)
# triangles)) - in the thing's own frame. No half space on purpose: Rapier 0.36.1 lets hulls sink through it (125 of
# 1,088 parts, through a thick box 1; _CLAUDE_/runs/261214_s07_core)
Shape = tuple[str, object]


class Engine(Protocol):
    def add_part(self, part: int, shape: Shape, mass: float, pose: np.ndarray, outer: Shape | None = None) -> None:
        """Make a part known; it gets a body with the next regroup. outer: the shape that meets the obstacles, where
        it is not the one that meets other parts"""

    def add_collider(self, key: int, shape: Shape, pose: np.ndarray, moving: bool, as_part: bool = False) -> None:
        """An obstacle that nothing can push. as_part: a part that is led, it meets others as parts meet"""

    def move_collider(self, key: int, pose: np.ndarray) -> None:
        """Where a moving obstacle is at the end of the next step"""

    def regroup(self, labels: np.ndarray, dynamic: np.ndarray) -> None:
        """Parts with the same label are one body from now on; what is not dynamic stands still. Pieces of a chunk
        take its motion with them, chunks whose members stay the same are left alone."""

    def step(self) -> None: ...

    def part_poses(self) -> np.ndarray:
        """(n, 7); NaN for numbers that were never added"""
