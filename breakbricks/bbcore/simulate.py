"""The simulation loop, and the child process that runs it: python -m bbcore.simulate <job> <raw> <progress>.

Blender writes a job file, this process writes the raw poses; if the engine dies, Blender lives. Start reading at
run()."""
import json
import sys
from dataclasses import asdict, dataclass

import numpy as np

from . import child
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
    outer: list | None      # per part: the shape that meets obstacles; None: the same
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
            engine.add_part(part, setup.shapes[part], setup.mass[part], setup.rest[part],
                            setup.outer[part] if setup.outer else None)
    led = {}                                                    # key -> poses per frame
    for key, collider in enumerate(setup.colliders):
        engine.add_collider(key, collider.shape, collider.poses[0], len(collider.poses) > 1)
        if len(collider.poses) > 1:
            led[key] = collider.poses
    for key, (part, path) in enumerate(sorted(setup.driven.items()), len(setup.colliders)):
        engine.add_collider(key, setup.shapes[part], path[0], True, as_part=True)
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
    arrays = {"rest": setup.rest, "mass": setup.mass, "gravity": np.asarray(setup.gravity, float),
              "plan_frames": plan.frames, "plan_labels": plan.labels, "plan_dynamic": plan.dynamic}
    for name, shapes in (("shape", setup.shapes), ("outer", setup.outer or ())):
        if any(kind != "HULL" for kind, _ in shapes):
            raise ValueError("parts are hulls")
        points = [np.asarray(points, float) for _, points in shapes]
        arrays[name] = np.concatenate(points) if points else np.empty((0, 3))
        arrays[name + "_first"] = np.r_[0, np.cumsum([len(p) for p in points], dtype=np.int64)]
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
        hulls = []
        for name in ("shape", "outer"):
            first, points = data[name + "_first"], data[name]
            hulls.append([("HULL", points[a:b]) for a, b in zip(first[:-1], first[1:], strict=True)])
        colliders = [Collider(_unpack(kind, f"collider_{i}", data), data[f"collider_{i}_poses"])
                     for i, kind in enumerate(head["colliders"])]
        driven = {part: data[f"driven_{part}"] for part in head["driven"]}
        engine = {name: tuple(v) if isinstance(v, list) else v for name, v in head["engine"].items()}
        setup = Setup(head["frame_start"], head["frame_end"], head["fps"], head["substeps"], head["time_scale"],
                      data["gravity"], head["friction"], data["rest"], hulls[0], hulls[1] or None, data["mass"], colliders, driven)
        plan = Plan(data["plan_frames"], data["plan_labels"], data["plan_dynamic"])
    return setup, plan, EngineSettings(**engine)


def save_raw(path, poses, frame_start):
    _write(path, {"poses": poses, "frame_start": np.int64(frame_start)})


def load_raw(path):
    with np.load(path) as data:
        return data["poses"], int(data["frame_start"])


def main(argv):
    """The raw file appears only when the run is complete"""
    job, raw, progress = argv

    def work(report):
        from .engine_rapier import RapierEngine
        report.stage("Simulating")
        setup, plan, settings = load_job(job)
        engine = RapierEngine(settings, setup.gravity, setup.time_scale / (setup.fps * setup.substeps), setup.friction)
        poses, done = run(setup, plan, engine, report)
        if not done:
            raise child.Cancelled
        if not np.isfinite(poses).all():
            raise ValueError("the simulation blew up: a part has no position any more")
        child.write_whole(raw, lambda path: save_raw(path, poses, setup.frame_start))

    return child.Report(progress).run(work)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
