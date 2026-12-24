"""The simulation loop, and the child process that runs it: python -m bbcore.simulate <job> <raw> <progress>.

Blender writes a job file, this process writes the raw poses; if the engine dies, Blender lives. Start reading at
run()."""
import json
import sys
from dataclasses import asdict, dataclass

import numpy as np

from . import child, impact, load
from . import poses as P
from .bonds import Bonds, Breaks
from .chunks import Plan
from .constants import FORMAT, EngineSettings

PRESSED_STEPS = 10          # how often per frame the force on standing parts is looked at, at most
LEAST = 0.25                # share of the force they hold below which a contact does not count


class Outdated(ValueError):
    """The file was written by another version"""


@dataclass(frozen=True)
class Collider:
    shape: tuple            # engine.Shape
    poses: np.ndarray       # (1, 7) fixed, or (n_frames, 7) led
    strength: float = 0.0   # > 0: a control object, it pushes with this many times the weight of what it meets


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
    pieces: list            # per part: [(k, 3) corners] in the part's own frame
    studs: list             # per part: (s, 6) foot and unit axis
    nested: np.ndarray      # (p, 2), colour (n,), cover (c, 3): what sits in what (nesting.py) ...
    colour: np.ndarray
    cover: np.ndarray
    whole: np.ndarray       # (n, 7) ... where the parts stand like this; rest, unless the run starts later
    mass: np.ndarray        # (n,) g
    colliders: list
    driven: dict            # part -> (n_frames, 7): led along its own keys
    joints: load.Joints | None = None       # rows as in Breaks.pairs, in sim space where the parts are whole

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
    on_impact: np.ndarray   # (m,) bool: opened because the chunk was knocked


def run(setup, bonds, engine, progress=None):
    """(poses (n_frames, n, 7) float32, finished); bonds holds the record of the breaks afterwards.
    progress(frames done, n_frames) returning False ends the run: then only the frames done come back."""
    n, frames = len(setup.rest), setup.n_frames
    for part in range(n):
        path = setup.driven.get(part)
        engine.add_part(part, setup.pieces[part], setup.studs[part], setup.mass[part],
                        setup.rest[part] if path is None else path[0], led=path is not None)
    watch = None
    if bonds.breaks.impact_n > 0 and setup.joints is not None:
        watch = impact.Impact(setup.joints, bonds.breaks.impact_n, setup.time_scale / (setup.fps * setup.substeps))
        engine.listen(impact.QUIET_N)
    engine.nest(setup.nested, setup.colour, setup.cover, setup.whole)
    led = [(engine.move_part, part, path) for part, path in sorted(setup.driven.items())]
    for key, collider in enumerate(setup.colliders):
        engine.add_collider(key, collider.shape, collider.poses[0], len(collider.poses) > 1,
                            collider.strength)
        if len(collider.poses) > 1:
            led.append((engine.move_collider, key, collider.poses))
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
    look, hold = max(1, round(setup.substeps / PRESSED_STEPS)), bonds.breaks.hold_n
    for k in range(frames):
        if k:
            paths = [(move, key, P.blend(path[k - 1][None], path[k][None], shares)) for move, key, path in led
                     if (path[k - 1] != path[k]).any()]
            for step in range(setup.substeps):
                for move, key, path in paths:
                    move(key, path[step])
                engine.step()
                # everything is asked of the engine before anything changes: a regroup ends its contacts. The knocks
                # first: they met the chunks of this step, and what gives way takes chunks apart
                touched = watch.look(engine, labels, dynamic, bonds, setup.frame_start + k - 1) \
                    if watch is not None and dynamic.any() else None
                changed = hold > 0 and step % look == 0 and dynamic.any() and bonds.give_way(
                    engine.pressed(LEAST * hold), setup.frame_start + k - 1)
                if changed or touched is not None:
                    labels, dynamic = bonds.groups(setup.frame_start + k - 1)
                    engine.regroup(labels, dynamic, touched)
                    moving |= dynamic
            pose, take = engine.frame_done(), free[moving[free]]
            out[k, take] = pose[take]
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
_JOINTS = ("kind", "count", "at", "way", "centre", "mass", "spin2", "radius", "least")


def save_job(path, setup, breaks, settings):
    arrays = {"rest": setup.rest, "mass": setup.mass, "gravity": np.asarray(setup.gravity, float),
              **{"break_" + name: getattr(breaks, name) for name in _BREAKS}}
    arrays.update(nested=setup.nested, colour=setup.colour, cover=setup.cover, whole=setup.whole)
    flat = [piece for some in setup.pieces for piece in some]
    arrays["piece"] = np.concatenate([*flat, np.empty((0, 3), np.float32)])
    arrays["piece_first"] = np.r_[0, np.cumsum([len(p) for p in flat], dtype=np.int64)]
    arrays["piece_part"] = np.repeat(np.arange(len(setup.pieces)), [len(some) for some in setup.pieces])
    arrays["stud"] = np.concatenate([*setup.studs, np.empty((0, 6), np.float32)])
    arrays["stud_part"] = np.repeat(np.arange(len(setup.studs)), [len(some) for some in setup.studs])
    head = {name: getattr(setup, name) for name in ("frame_start", "frame_end", "fps", "substeps", "time_scale",
                                                    "friction")}
    head.update(format=FORMAT, engine=asdict(settings), hold_n=float(breaks.hold_n))
    head["impact_n"] = float(breaks.impact_n)
    if setup.joints is not None:
        arrays.update({"joint_" + name: getattr(setup.joints, name) for name in _JOINTS
                       if getattr(setup.joints, name) is not None})
    head["colliders"] = [_pack(c.shape, f"collider_{i}", arrays) for i, c in enumerate(setup.colliders)]
    head["strength"] = [float(c.strength) for c in setup.colliders]
    for i, collider in enumerate(setup.colliders):
        arrays[f"collider_{i}_poses"] = collider.poses
    head["driven"] = sorted(int(part) for part in setup.driven)
    for part in head["driven"]:
        arrays[f"driven_{part}"] = setup.driven[part]
    _write(path, {"head": json.dumps(head), **arrays})


def load_job(path):
    with np.load(path) as data:
        head = _head(data)
        n = len(data["rest"])
        first, points, part = data["piece_first"], data["piece"], data["piece_part"].tolist()
        pieces = [[] for _ in range(n)]
        for p, a, b in zip(part, first[:-1].tolist(), first[1:].tolist(), strict=True):
            pieces[p].append(points[a:b])
        studs = np.split(data["stud"], np.searchsorted(data["stud_part"], np.arange(1, n)))
        colliders = [Collider(_unpack(kind, f"collider_{i}", data), data[f"collider_{i}_poses"],
                              head["strength"][i])
                     for i, kind in enumerate(head["colliders"])]
        driven = {part: data[f"driven_{part}"] for part in head["driven"]}
        engine = {name: tuple(v) if isinstance(v, list) else v for name, v in head["engine"].items()}
        setup = Setup(head["frame_start"], head["frame_end"], head["fps"], head["substeps"], head["time_scale"],
                      data["gravity"], head["friction"], data["rest"], pieces, studs,
                      *(data[name] for name in ("nested", "colour", "cover", "whole", "mass")), colliders, driven,
                      load.Joints(data["break_pairs"], **{name: data["joint_" + name] for name in _JOINTS if "joint_" + name in data})
                      if "joint_kind" in data else None)
        breaks = Breaks(*(data["break_" + name] for name in _BREAKS), head["hold_n"], head["impact_n"])
    return setup, breaks, EngineSettings(**engine)


def save_raw(path, poses, frame_start, bonds):
    plan = bonds.plan()
    _write(path, {"format": np.int64(FORMAT), "poses": poses, "frame_start": np.int64(frame_start),
                  "plan_frames": plan.frames, "plan_labels": plan.labels, "plan_dynamic": plan.dynamic,
                  "opened_at": bonds.opened_at, "yielded": np.array(bonds.yielded, np.int64).reshape(-1, 2),
                  "on_impact": bonds.on_impact})


def load_raw(path):
    with np.load(path) as data:
        if "format" not in data or int(data["format"]) != FORMAT:
            raise Outdated("made by another version of Breakbricks")
        return Raw(data["poses"], int(data["frame_start"]),
                   Plan(data["plan_frames"], data["plan_labels"], data["plan_dynamic"]), data["opened_at"],
                   data["yielded"], data["on_impact"])


def main(argv):
    """The raw file appears only when the run is complete"""
    job, raw, progress = argv

    def work(report):
        from .engine_rapier import RapierEngine
        report.stage("Simulating")
        setup, breaks, settings = load_job(job)
        bonds = Bonds(breaks, setup.frame_start)
        engine = RapierEngine(settings, setup.gravity, setup.time_scale / (setup.fps * setup.substeps), setup.friction)

        def tell(done, of):                 # run() counts the frames done, the user reads the frames of the scene
            report.text = f"Frame {setup.frame_start + done - 1} of {setup.frame_end}"
            return report(done, of)
        poses, done = run(setup, bonds, engine, tell)
        if not done:
            raise child.Cancelled
        if not np.isfinite(poses).all():
            raise ValueError("the simulation blew up: a part has no position any more")
        child.write_whole(raw, lambda path: save_raw(path, poses, setup.frame_start, bonds))

    return child.Report(progress).run(work)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
