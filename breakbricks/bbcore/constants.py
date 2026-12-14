"""Values shared by the whole core."""
from dataclasses import dataclass

NEVER = 2 ** 31 - 1                 # break frame: this connection stays closed
FROM_START = -(2 ** 31)             # break frame: cut by hand, open in every frame
KIND = ("stud", "pin/bar", "axle", "clip", "hinge", "other", "fastened")
FORMAT = 2                          # of model.json, job.npz and raw.npz; another one: made by another version
RELEASE, HOLD = 0, 1                # behaviours of a collection: breaks by control / holds


@dataclass(frozen=True)
class EngineSettings:
    """Measured in _CLAUDE_/runs/261213_bullet_jitter (wall) and 261214_s02_real_model (Galaxy Explorer)."""
    scale: float = 10.0             # engine length = metres * scale, gravity scaled alike
    solver_iterations: int = 4
    length_unit: float = 0.3
    contact_softness: tuple[float, float] = (600.0, 10.0)
    static_contact_softness: tuple[float, float] = (1200.0, 10.0)
    max_corrective_velocity: float = 1.0    # times length_unit: how fast overlapping shapes may be pushed apart
    linear_damping: float = 0.04
    angular_damping: float = 0.1
    restitution: float = 0.0
    can_sleep: bool = True
