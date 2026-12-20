"""What the simulation loop needs from a physics engine. engine_rapier.py is the one that is shipped; another engine
only has to offer these calls. Lengths in mm, masses in g, poses x y z qw qx qy qz."""
from typing import Protocol

import numpy as np

# ("HULL", (k, 3) points) | ("BOX", (3,) half extents) | ("BALL", (1,) radius) | ("MESH", ((k, 3) points, (m, 3)
# triangles)) - in the thing's own frame. No half space on purpose: Rapier 0.36.1 lets hulls sink through it (125 of
# 1,088 parts, through a thick box 1; _CLAUDE_/runs/261214_s07_core)
Shape = tuple[str, object]


class Engine(Protocol):
    def add_part(self, part: int, pieces: list, studs: np.ndarray, mass: float, pose: np.ndarray,
                 led: bool = False) -> None:
        """Make a part known; it gets a body with the next regroup. pieces: [(k, 3) corners], studs: (s, 6) foot and
        unit axis, both in the part's own frame. led: it follows move_part and nothing can push it"""

    def nest(self, nested: np.ndarray, colour: np.ndarray, cover: np.ndarray, whole: np.ndarray) -> None:
        """What sits in what (nesting.py) where all parts stand at the poses whole. Once, before the first regroup"""

    def add_collider(self, key: int, shape: Shape, pose: np.ndarray, moving: bool, strength: float = 0.0) -> None:
        """An obstacle that nothing can push. strength > 0: it passes through everything and pushes what it meets with
        at most that many times its weight (BALL, BOX or HULL: a mesh has no inside)"""

    def move_collider(self, key: int, pose: np.ndarray) -> None:
        """Where a moving obstacle is at the end of the next step. Only asked for steps in which it moves"""

    def move_part(self, part: int, pose: np.ndarray) -> None:
        """The same for a led part"""

    def listen(self, quiet: float) -> None:
        """Tell knocks of at least quiet N from now on. Before the first regroup; without it none are told"""

    def regroup(self, labels: np.ndarray, dynamic: np.ndarray, touched: np.ndarray | None = None) -> None:
        """Parts with the same label are one body from now on; what is not dynamic stands still. Pieces of a chunk
        take its motion with them, chunks whose members stay the same are left alone. touched (n,) bool: the chunks
        break from a knock on these parts; pieces without any of them take the motion from before the last step"""

    def step(self) -> None: ...

    def part_poses(self) -> np.ndarray:
        """(n, 7); NaN for numbers that were never added"""

    def frame_done(self) -> np.ndarray:
        """part_poses() after each frame; what has come apart since the last one meets from now on"""

    def pressed(self, least: float) -> np.ndarray:
        """(n,) N on every standing part from moving ones in the last step; contacts below least are left out"""

    def knocks(self) -> list[tuple[int, float, object]]:
        """What met moving chunks of several parts in the last step: (part, N, contact). N is
        never too small, loads() is exact. Ask before the next regroup"""

    def loads(self, knocks: list) -> tuple[np.ndarray, np.ndarray]:
        """(force (k, 3) N, torque (k, 3) N mm about the part's origin) of knocks, each in its part's own frame.
        Knocks of earlier steps stay valid"""

    def closing(self, knocks: list) -> float:
        """mm/s, never too small: so fast did the two sides of any of these knocks move towards each other before it.
        Endless where an obstacle or a led part was on the move"""
