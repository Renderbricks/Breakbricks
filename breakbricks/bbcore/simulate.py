"""The simulation loop, and the child process that runs it: python -m bbcore.simulate <job> <raw> <progress>.

Blender writes a job file, this process writes the raw poses; if the engine dies, Blender lives. Start reading at
run()."""
import json
import os
import sys
import time
from dataclasses import asdict, dataclass

import numpy as np

from . import poses as P
from .chunks import Plan
from .constants import EngineSettings


@dataclass(frozen=True)
class Collider:
    shape: tuple            # engine.Shape
    poses: np.ndarray       # (1, 7) fixed, or (n_frames, 7) led


@dataclass(frozen=True)
class Setup:
    frame_start: int
    frame_end: int
    fps: float
    substeps: int
    time_scale: float       # 1 = real time; one step lasts time_scale / (fps * substeps)
    gravity: np.ndarray     # (3,) mm/s2
    friction: float
    rest: np.ndarray        # (n, 7) sim space
    shapes: list            # per part: engine.Shape in the part's own frame
    mass: np.ndarray        # (n,) g
    colliders: list
    driven: dict            # part -> (n_frames, 7): led along its own keys

    @property
    def n_frames(self):
        return self.frame_end - self.frame_start + 1


def run(setup, plan, engine, progress=None):
    """(poses (n_frames, n, 7) float32, finished). progress(frames done, n_frames) returning False ends the run: then
    only the frames done come back."""
    n, frames = len(setup.rest), setup.n_frames
    for part in range(n):
        if part not in setup.driven:
            engine.add_part(part, setup.shapes[part], setup.mass[part], setup.rest[part])
    led = {}                                                    # key -> poses per frame
    for key, collider in enumerate(setup.colliders):
        engine.add_collider(key, collider.shape, collider.poses[0], len(collider.poses) > 1)
        if len(collider.poses) > 1:
            led[key] = collider.poses
    for key, (part, path) in enumerate(sorted(setup.driven.items()), len(setup.colliders)):
        engine.add_collider(key, setup.shapes[part], path[0], True)
        led[key] = path
    free = np.array([part for part in range(n) if part not in setup.driven], np.int64)
    out = np.empty((frames, n, 7), np.float32)
    out[:] = setup.rest
    for part, path in setup.driven.items():
        out[:, part] = path
    rows = {int(frame): row for row, frame in enumerate(plan.frames)}
    shares = np.arange(1, setup.substeps + 1) / setup.substeps
    moving = np.zeros(n, bool)                                  # has a body that moves now, or had one
    for k in range(frames):
        if k:
            paths = {key: P.blend(path[k - 1][None], path[k][None], shares) for key, path in led.items()
                     if (path[k - 1] != path[k]).any()}
            for step in range(setup.substeps):
                for key, path in paths.items():
                    engine.move_collider(key, path[step])
                engine.step()
            take = free[moving[free]]
            if len(take):
                out[k, take] = engine.part_poses()[take]
        row = rows.get(setup.frame_start + k)
        if row is not None and k < frames - 1:
            engine.regroup(plan.labels[row], plan.dynamic[row])
            moving |= plan.dynamic[row]
        if progress is not None and progress(k + 1, frames) is False:
            return out[:k + 1], k + 1 == frames
    return out, True


# -- files --------------------------------------------------------------------------------------------------------
def _pack(shape, name, arrays):
    if shape[0] == "MESH":
        arrays[name], arrays[name + "_faces"] = np.asarray(shape[1][0], float), np.asarray(shape[1][1], np.int64)
    else:
        arrays[name] = np.asarray(shape[1], float)
    return shape[0]


def _unpack(kind, name, data):
    return kind, (data[name], data[name + "_faces"]) if kind == "MESH" else data[name]


def _write(path, arrays):
    with open(path, "wb") as handle:
        np.savez_compressed(handle, **arrays)


def save_job(path, setup, plan, settings):
    kinds = sorted({shape[0] for shape in setup.shapes})
    if set(kinds) - {"HULL"}:
        raise ValueError("parts are hulls")
    points = [np.asarray(shape[1], float) for shape in setup.shapes]
    arrays = {"rest": setup.rest, "mass": setup.mass, "gravity": np.asarray(setup.gravity, float),
              "points": np.concatenate(points), "first": np.r_[0, np.cumsum([len(p) for p in points])],
              "plan_frames": plan.frames, "plan_labels": plan.labels, "plan_dynamic": plan.dynamic}
    head = {name: getattr(setup, name) for name in ("frame_start", "frame_end", "fps", "substeps", "time_scale",
                                                    "friction")}
    head["engine"] = asdict(settings)
    head["colliders"] = [_pack(c.shape, f"collider_{i}", arrays) for i, c in enumerate(setup.colliders)]
    for i, collider in enumerate(setup.colliders):
        arrays[f"collider_{i}_poses"] = collider.poses
    head["driven"] = sorted(int(part) for part in setup.driven)
    for part in head["driven"]:
        arrays[f"driven_{part}"] = setup.driven[part]
    _write(path, {"head": json.dumps(head), **arrays})


def load_job(path):
    with np.load(path) as data:
        head = json.loads(str(data["head"]))
        first, points = data["first"], data["points"]
        shapes = [("HULL", points[a:b]) for a, b in zip(first[:-1], first[1:], strict=True)]
        colliders = [Collider(_unpack(kind, f"collider_{i}", data), data[f"collider_{i}_poses"])
                     for i, kind in enumerate(head["colliders"])]
        driven = {part: data[f"driven_{part}"] for part in head["driven"]}
        engine = {name: tuple(v) if isinstance(v, list) else v for name, v in head["engine"].items()}
        setup = Setup(head["frame_start"], head["frame_end"], head["fps"], head["substeps"], head["time_scale"],
                      data["gravity"], head["friction"], data["rest"], shapes, data["mass"], colliders, driven)
        plan = Plan(data["plan_frames"], data["plan_labels"], data["plan_dynamic"])
    return setup, plan, EngineSettings(**engine)


def save_raw(path, poses, frame_start):
    _write(path, {"poses": poses, "frame_start": np.int64(frame_start)})


def load_raw(path):
    with np.load(path) as data:
        return data["poses"], int(data["frame_start"])


# -- child process --------------------------------------------------------------------------------------------------
def _report(path, frame, of, state, message=""):
    temporary = path + ".tmp"
    with open(temporary, "w", encoding="utf-8") as handle:
        json.dump({"frame": frame, "of": of, "state": state, "message": message}, handle)
    for _ in range(20):
        try:
            return os.replace(temporary, path)
        except PermissionError:             # Windows: Blender is reading it this moment
            time.sleep(0.02)


def main(argv):
    """0 done, 1 cancelled, 2 error; the raw file exists only after 0. A file "cancel" beside the progress file
    ends the run."""
    job, raw, progress = argv
    stop = os.path.join(os.path.dirname(os.path.abspath(progress)), "cancel")
    said = [0.0]
    frames = 0

    def tell(frame, of):
        now = time.monotonic()
        if now - said[0] > 0.2:
            said[0] = now
            _report(progress, frame, of, "run")
        return not os.path.exists(stop)

    try:
        from .engine_rapier import RapierEngine
        setup, plan, settings = load_job(job)
        frames = setup.n_frames
        engine = RapierEngine(settings, setup.gravity, setup.time_scale / (setup.fps * setup.substeps), setup.friction)
        poses, done = run(setup, plan, engine, tell)
        if not done:
            _report(progress, len(poses), frames, "cancelled")
            return 1
        if not np.isfinite(poses).all():
            raise ValueError("the simulation blew up: a part has no position any more")
        save_raw(raw + ".part", poses, setup.frame_start)
        os.replace(raw + ".part", raw)
        _report(progress, frames, frames, "done")
        return 0
    except BaseException as error:          # the engine's own panics are no Exception
        _report(progress, 0, frames, "error", f"{type(error).__name__}: {error}")
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
