"""Prepare a model: from its .zmbx and where its parts stand in Blender to the break net and the collision shapes.
Runs as a child process: python -m bbcore.prepare <request> <folder> <progress>. Start reading at prepare()."""
import json
import os
import sys
import time
from dataclasses import dataclass

import numpy as np

from . import _vendor, child
from . import ldraw as L
from . import model as M
from . import net as N
from . import points as T
from .constants import FORMAT

DATA = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")
MOVED_MM, MOVED_AXIS = 0.5, 0.02    # farther from the file's place, or an axis turned more (about 1 degree): moved
AT_LEAST = 0.5                      # share of the parts that must stand as in the file


class PrepareError(Exception):
    """The text is shown to the user"""
    for_user = True


@dataclass
class Standing:
    model_to_world: np.ndarray      # (4, 4) model space mm -> world
    mm_per_unit: float              # real millimetres per world unit
    matrix: np.ndarray              # (n, 4, 4) part frame -> model space, as the parts stand now
    moved: np.ndarray               # (n,) bool: not where the file has it


def standing(world, ordinal, of_file):
    """Where the model is, and where in it every part is. world: (n, 4, 4) of the objects, ordinal: (n,) their place
    in the file's list, of_file: (m, 4, 4) the file's matrices. Every part alone tells where the model is; the median
    of all is right as long as most parts stand as in the file."""
    if ordinal.max(initial=-1) >= len(of_file):
        raise PrepareError("The scene does not match the file: it has parts that the file does not have")
    world, own = np.asarray(world, float), of_file[ordinal]
    a = np.median(world @ np.linalg.inv(own), axis=0)
    size = np.linalg.norm(a[:3, :3], axis=0)
    if size.min() < 1e-9:
        raise PrepareError("The scene does not match the file")
    now = np.linalg.solve(a, world)
    off = np.linalg.norm(now[:, :3, 3] - own[:, :3, 3], axis=1)
    turned = np.linalg.norm(now[:, :3, :3] - own[:, :3, :3], axis=1).max(1)
    moved = (off > MOVED_MM) | (turned > MOVED_AXIS)
    if moved.mean() > 1 - AT_LEAST:
        raise PrepareError(f"The scene does not match the file: {moved.sum()} of {len(moved)} parts are not where the "
                           "file has them")
    square = a[:3, :3] / size
    if np.ptp(size) > 1e-3 * size.max() or np.abs(square.T @ square - np.eye(3)).max() > 1e-3 or np.linalg.det(
            square) < 0:
        raise PrepareError("The model's scale must be the same on all three axes and not negative")
    return Standing(a, float(1 / size.mean()), np.where(moved[:, None, None], now, own), moved)


def prepare(path, world, ordinal, by_name, report):
    """(net, shapes, info): info is what the panel shows and what later steps need"""
    zmbx = _vendor.load("zmbx")
    if not os.path.isfile(path):
        raise PrepareError(f"There is no file {path}")
    report.stage("Reading the model")
    try:
        scene = zmbx.read_scene(path)
    except zmbx.ZmbxError as error:
        raise PrepareError(str(error)) from error
    listed = scene["parts"]
    name = os.path.basename(path)
    if by_name and len(world) != len(listed):
        raise PrepareError(f"{name} has {len(listed)} parts, the model in the scene {len(world)}: this is not its "
                           "file, or parts were added or deleted")
    place = standing(world, ordinal, np.array([p["matrix"] for p in listed], float).reshape(-1, 4, 4))
    # the scene as it stands now: moved, deleted and duplicated parts included
    scene = {**scene, "parts": [{**listed[o], "matrix": m.reshape(-1).tolist()}
                                for o, m in zip(ordinal.tolist(), place.matrix, strict=True)]}
    report.stage("Finding the connections")
    listed = _vendor.load("mb_to_ldraw").read_list(DATA)[0]
    table = T.load(os.path.join(DATA, "points.json.gz"), {entry["ldraw"] for entry in listed.values()})
    model = M.read(scene, listed, table)
    found = N.build(scene, model.parts, model.table, _vendor.load("ldraw_snap").fits)
    whole, shapes, info = _solid(model, found, report)
    return whole, shapes, {**info, "kind": "zmbx", "moved": np.flatnonzero(place.moved).tolist(),
                           "model_to_world": place.model_to_world.tolist(), "mm_per_unit": place.mm_per_unit,
                           "file": name, **zmbx.fingerprint(path)}


def prepare_ldraw(request, report):
    """prepare() for a model of LDraw parts. request: ldraw.Request, there is no file"""
    size = np.linalg.norm(request.root[:3, :3], axis=0)
    square = request.root[:3, :3] / np.maximum(size, 1e-12)
    if size.min() < 1e-9 or np.ptp(size) > 1e-3 * size.max() or np.abs(square.T @ square - np.eye(3)).max() > 1e-3:
        raise PrepareError("The model's scale must be the same on all three axes")
    report.stage("Finding the connections")
    fits = _vendor.load("ldraw_snap").fits
    read = L.read(request, T.load(os.path.join(DATA, "points.json.gz"), request.names), fits)
    found = N.linked(read.model.n, read.model.points, read.model.reason, fits)
    if not len(found.pairs) and (found.reason == 0).sum() >= L.MANY:
        raise PrepareError("No part of this model is connected to another one. Breakbricks needs the parts in LDraw's own "
                           "frame and all in one size, as Renderdraw and ImportLDraw leave them")
    whole, shapes, info = _solid(read.model, found, report)
    return whole, shapes, {**info, "kind": "ldraw", "moved": [], "model_to_world": read.model_to_world.tolist(),
                           "mm_per_unit": read.mm_per_unit, "ldu_from": read.ldu_from,
                           "stretched": read.stretched, "mirrored": read.mirrored}


def _solid(model, found, report):
    """From the model and its connections to what the simulation needs, and what is known of both kinds of model"""
    from . import engine_rapier as engine
    report.check()
    report.stage("Fastening loose parts")
    whole = M.fasten_loose(model, found, engine)
    report.check()
    report.stage("Building collision shapes")

    def tell(share):
        if not report(1000 * share, 1000):
            raise child.Cancelled

    start = time.time()
    shapes = M.shapes_of(model, engine, tell)
    print(f"collision shapes: {time.time() - start:.1f} s")
    alone = np.ones(model.n, bool)
    alone[found.pairs.reshape(-1)] = False
    return whole, shapes, {
        "format": FORMAT, "parts": model.n, "with_data": int((found.reason == 0).sum()),
        "loose": np.flatnonzero(alone).tolist(), "fastened": len(whole.pairs) - len(found.pairs),
        "connections": len(found.pairs), "groups": int(N.components(whole.n_parts, whole.pairs).max()) + 1,
        "pieces": len(shapes.piece_part), "studs": len(shapes.stud), "nested": len(shapes.nested),
        "blind": shapes.blind}


def save_request(path, zmbx_path, world, ordinal, by_name):
    """by_name: the order comes from the object names only, then every part of the file must be there"""
    np.savez(path, zmbx=str(zmbx_path), world=np.asarray(world, float), ordinal=np.asarray(ordinal, np.int64),
             by_name=bool(by_name))


def main(argv):
    """Writes net.npz, shapes.npz and, last, model.json into the folder"""
    request, folder, progress = argv

    def work(report):
        with np.load(request) as data:
            of_ldraw = "kind" in data.files
            if not of_ldraw:
                net, shapes, info = prepare(str(data["zmbx"]), data["world"], data["ordinal"], bool(data["by_name"]),
                                            report)
        if of_ldraw:
            net, shapes, info = prepare_ldraw(L.load_request(request), report)
        child.write_whole(os.path.join(folder, "net.npz"), lambda p: N.save(net, p))
        child.write_whole(os.path.join(folder, "shapes.npz"), lambda p: M.save_shapes(shapes, p))

        def note(path):
            with open(path, "w", encoding="utf-8") as handle:
                json.dump(info, handle)
        child.write_whole(os.path.join(folder, "model.json"), note)

    return child.Report(progress).run(work)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
