"""Values shared by the whole core."""
from dataclasses import dataclass

NEVER = 2 ** 31 - 1                 # break frame: this connection stays closed
FROM_START = -(2 ** 31)             # break frame: cut by hand, open in every frame
KIND = ("stud", "pin/bar", "axle", "clip", "hinge", "other", "fastened")
FORMAT = 4                          # of model.json, job.npz and raw.npz; another one: made by another version
RELEASE, HOLD = 0, 1                # behaviours of a collection: breaks by control / holds


@dataclass(frozen=True)
class EngineSettings:
    """Measured in _CLAUDE_/runs/261213_bullet_jitter (wall), 261214_s02_real_model and, what keeps the parts calm,
    261214_s09_penetration (Galaxy Explorer, twelve slightly different ball paths per setting)."""
    scale: float = 10.0             # engine length = metres * scale, gravity scaled alike
    solver_iterations: int = 8
    contact_recycling: bool = False         # reused contacts let round parts rock for ever
    length_unit: float = 0.3
    contact_softness: tuple[float, float] = (600.0, 10.0)
    static_contact_softness: tuple[float, float] = (1200.0, 10.0)
    max_corrective_velocity: float = 1.0    # times length_unit: how fast overlapping shapes may be pushed apart
    linear_damping: float = 0.04
    angular_damping: float = 0.1
    restitution: float = 0.0
    can_sleep: bool = True
    brake: tuple[int, float] = (4, 100.0)   # frames, 1/s: damping for a body that moves to and fro on the spot
    whirl: float = 25.0                     # rad/s: no part turns faster, 60 degrees per frame
    push_rate: float = 0.05                 # share of its depth per step by which a control pushes a part out ...
    push_speed: float = 600.0               # ... but not faster than this, mm/s
    jammed_steps: int = 5                   # so long may a pushed part not follow, then it is pushed level ...
    jammed_up: float = 0.5                  # ... and up by this share
