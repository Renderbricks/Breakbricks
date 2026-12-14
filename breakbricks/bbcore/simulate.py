"""The simulation loop, and the child process that runs it: python -m bbcore.simulate <job> <raw> <progress>.

Blender writes a job file, this process writes the raw poses; if the engine dies, Blender lives. Start reading at
run()."""
import json
import sys
from dataclasses import asdict, dataclass

import numpy as np

from . import child
from . import poses as P
from .bonds import Bonds, Breaks
from .chunks import Plan
from .constants import FORMAT, EngineSettings


class Outdated(ValueError):
    """The file was written by another version"""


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


@dataclass(frozen=True)
class Raw:
    """What a simulation left"""
    poses: np.ndarray       # (n_frames, n, 7) float32
    frame_start: int
    plan: Plan              # the chunks as they were, with what gave way
    opened_at: np.ndarray   # (m,) int64: the frame every connection opened at, NEVER: closed at the end
    yielded: np.ndarray     # (k, 2) int64: frame and part of everything that gave way under pressure, in order


def run(setup, bonds, engine, progress=None):
    """(poses (n_frames, n, 7) float32, finished); bonds holds the record of the breaks afterwards.
    progress(frames done, n_frames) returning False ends the run: then only the frames done come back."""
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
    shares = np.arange(1, setup.substeps + 1) / setup.substeps
    bonds.due(setup.frame_start)
    labels, dynamic = bonds.groups(setup.frame_start)
    engine.regroup(labels, dynamic)
    moving = dynamic.copy()                                     # has a body that moves now, or had one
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
            if bonds.due(setup.frame_start + k):
                labels, dynamic = bonds.groups(setup.frame_start + k)
                if k < frames - 1:
                    engine.regroup(labels, dynamic)
                    moving |= dynamic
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


def _head(data):
    """The head of a job file that this version wrote"""
    head = json.loads(str(data["head"])) if "head" in data else {}
    if head.get("format") != FORMAT:
        raise Outdated("made by another version of Breakbricks")
    return head


_BREAKS = ("pairs", "frame", "anchored", "anchor_until", "unit", "firm", "yields")


def save_job(path, setup, breaks, settings):
    arrays = {"rest": setup.rest, "mass": setup.mass, "gravity": np.asarray(setup.gravity, float),
              **{"break_" + name: getattr(breaks, name) for name in _BREAKS}}
    for name, shapes in (("shape", setup.shapes), ("outer", setup.outer or ())):
        if any(kind != "HULL" for kind, _ in shapes):
            raise ValueError("parts are hulls")
        points = [np.asarray(points, float) for _, points in shapes]
        arrays[name] = np.concatenate(points) if points else np.empty((0, 3))
        arrays[name + "_first"] = np.r_[0, np.cumsum([len(p) for p in points], dtype=np.int64)]
    head = {name: getattr(setup, name) for name in ("frame_start", "frame_end", "fps", "substeps", "time_scale",
                                                    "friction")}
    head.update(format=FORMAT, engine=asdict(settings), hold_n=float(breaks.hold_n))
    head["colliders"] = [_pack(c.shape, f"collider_{i}", arrays) for i, c in enumerate(setup.colliders)]
    for i, collider in enumerate(setup.colliders):
        arrays[f"collider_{i}_poses"] = collider.poses
    head["driven"] = sorted(int(part) for part in setup.driven)
    for part in head["driven"]:
        arrays[f"driven_{part}"] = setup.driven[part]
    _write(path, {"head": json.dumps(head), **arrays})


def load_job(path):
    with np.load(path) as data:
        head = _head(data)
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
        breaks = Breaks(*(data["break_" + name] for name in _BREAKS), head["hold_n"])
    return setup, breaks, EngineSettings(**engine)


def save_raw(path, poses, frame_start, bonds):
    plan = bonds.plan()
    _write(path, {"format": np.int64(FORMAT), "poses": poses, "frame_start": np.int64(frame_start),
                  "plan_frames": plan.frames, "plan_labels": plan.labels, "plan_dynamic": plan.dynamic,
                  "opened_at": bonds.opened_at, "yielded": np.array(bonds.yielded, np.int64).reshape(-1, 2)})


def load_raw(path):
    with np.load(path) as data:
        if "format" not in data or int(data["format"]) != FORMAT:
            raise Outdated("made by another version of Breakbricks")
        return Raw(data["poses"], int(data["frame_start"]),
                   Plan(data["plan_frames"], data["plan_labels"], data["plan_dynamic"]), data["opened_at"],
                   data["yielded"])


def main(argv):
    """The raw file appears only when the run is complete"""
    job, raw, progress = argv

    def work(report):
        from .engine_rapier import RapierEngine
        report.stage("Simulating")
        setup, breaks, settings = load_job(job)
        bonds = Bonds(breaks, setup.frame_start)
        engine = RapierEngine(settings, setup.gravity, setup.time_scale / (setup.fps * setup.substeps), setup.friction)
        poses, done = run(setup, bonds, engine, report)
        if not done:
            raise child.Cancelled
        if not np.isfinite(poses).all():
            raise ValueError("the simulation blew up: a part has no position any more")
        child.write_whole(raw, lambda path: save_raw(path, poses, setup.frame_start, bonds))

    return child.Report(progress).run(work)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
