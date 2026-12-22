"""Read the animated scene: control objects, obstacles and hand-animated parts, frame by frame, in sim space."""
from dataclasses import dataclass, field

import bpy
import numpy as np

from ..bbcore import poses as P
from ..bbcore.schedule import Volume
from ..bbcore.simulate import Collider
from . import bake
from . import scene as model_scene
from .job import UserError

SLAB_MM = 500.0                 # a flat obstacle is this thick, so that nothing is pressed through it
RIM = 120                       # corners that are enough for a round floor
MANY_FACES = 20_000             # beyond this nobody asks whether a mesh is convex: its triangles do as well


@dataclass
class Sampled:
    volumes: list = field(default_factory=list)     # schedule.Volume
    colliders: list = field(default_factory=list)   # simulate.Collider: pushing control objects and obstacles
    driven: dict = field(default_factory=dict)      # part number -> (n_frames, 7), relative to rest
    notes: list = field(default_factory=list)       # what the user should know


def controls(empty):
    """The control objects of a model"""
    found = empty.breakbricks.controls
    return [ob for ob in found.all_objects if ob.type == "EMPTY" and ob.empty_display_type in ("SPHERE", "CUBE")
            ] if found else []


def obstacles(empty, scene):
    """Mesh objects of the collider collections, without the model's own parts"""
    out = {}
    for entry in empty.breakbricks.colliders:
        for ob in entry.collection.all_objects if entry.collection else ():
            if ob.type == "MESH" and not model_scene.belongs(ob, empty) and scene.objects.get(ob.name) == ob:
                out[ob.name] = ob
    return list(out.values())


def switched_off(ob):
    """Disabled in viewports or outside the view layer: Blender does not work out where it is"""
    if bpy.context.view_layer.objects.get(ob.name) != ob:
        return True
    return ob.hide_viewport or all(collection.hide_viewport for collection in ob.users_collection)


def on(objects, notes):
    """Without the objects that are switched off; they are named"""
    for ob in objects:
        if switched_off(ob):
            notes.append(f"{ob.name} is disabled in viewports or not in the view layer and left out")
    return [ob for ob in objects if not switched_off(ob)]


def sample(context, prepared, first, last):
    """Generator (job.py) that returns Sampled"""
    scene, empty = context.scene, prepared.empty
    to_sim = np.diag([prepared.mm, prepared.mm, prepared.mm, 1.0])
    out, shapes = Sampled(), {}
    control, block = (on(found, out.notes) for found in (controls(empty), obstacles(empty, scene)))
    hand = {int(n): prepared.objects[n] for n in np.flatnonzero(bake.hand_layer(prepared.objects))}
    off = [ob.name for ob in hand.values() if switched_off(ob) and model_scene.animated(ob)]
    if off:
        raise UserError(f"{off[0]} is moved by hand but disabled in viewports or not in the view layer: "
                        "its motion cannot be read")
    watched = [empty, *control, *block, *hand.values()]
    frames = last - first + 1
    seen = np.empty((frames, len(watched), 4, 4))
    now = scene.frame_current, scene.frame_subframe
    try:
        for k in range(frames):
            scene.frame_set(first + k)
            graph = context.evaluated_depsgraph_get()
            for i, ob in enumerate(watched):
                seen[k, i] = ob.evaluated_get(graph).matrix_world
            if k == 0:
                middle = prepared.shapes.centre.mean(0) @ prepared.to_sim[:3, :3].T + prepared.to_sim[:3, 3]
                for i, ob in enumerate(block, 1 + len(control)):
                    shapes[i] = mesh_shape(ob.evaluated_get(graph), to_sim @ seen[0, i], middle)
            yield "Reading the scene", k + 1, frames
    finally:
        scene.frame_set(now[0], subframe=now[1])
    if np.abs(seen[:, 0] - seen[0, 0]).max() > 1e-5 * max(1.0, np.abs(seen[0, 0]).max()):
        raise UserError(f"{empty.name} is animated: models that move as a whole come in a later version")
    seen = to_sim @ seen
    for i, ob in enumerate(control, 1):
        _control(out, ob, seen[:, i])
    for i, ob in enumerate(block, 1 + len(control)):
        if shapes[i] is None:
            out.notes.append(f"{ob.name} has no faces and is no obstacle")
            continue
        path, size = split(seen[:, i])
        if np.ptp(size, axis=0).max() > 1e-3 * size.max():
            out.notes.append(f"{ob.name} changes its size: as an obstacle it keeps the size of frame {first}")
        out.colliders.append(Collider(shapes[i], _still(path)))
    rest = to_sim @ prepared.rest_world
    centre = prepared.shapes.centre @ prepared.to_sim[:3, :3].T + prepared.to_sim[:3, 3]
    for (number, _ob), world in zip(hand.items(), np.moveaxis(seen[:, 1 + len(control) + len(block):], 1, 0),
                                    strict=True):
        turn = P.from_matrices(split_rigid(world @ np.linalg.inv(rest[number])))
        path = turn.copy()                          # a turn about the origin -> the pose of the part's centre
        path[:, :3] = turn[:, :3] + P.rotate(turn[:, 3:], centre[number][None])
        if np.abs(path - path[0]).max() > 1e-3 or np.linalg.norm(path[0, :3] - centre[number]) > 1e-2:
            out.driven[number] = path
    return out


def _control(out, ob, world):
    radius = ob.empty_display_size
    world = world @ np.diag([radius, radius, radius, 1.0])
    settings, kind = ob.breakbricks_control, "BALL" if ob.empty_display_type == "SPHERE" else "BOX"
    path, size = split(world)
    push = settings.push
    if push and size.min() <= 0:
        push = False
        out.notes.append(f"{ob.name} has the size zero at times and does not push")
    elif push and np.ptp(size, axis=0).max() > 1e-3 * size.max():
        push = False
        out.notes.append(f"{ob.name} changes its size: it releases but does not push")
    out.volumes.append(Volume("SPHERE" if kind == "BALL" else "BOX", world, settings.delay, settings.spread,
                              settings.seed, push))
    if not push:
        return
    size = size[0]
    if kind == "BOX":
        shape = ("BOX", size)
    elif np.ptp(size) < 1e-3 * size.max():
        shape = ("BALL", size[:1])
    else:
        shape = ("HULL", ball_points() * size)
    out.colliders.append(Collider(shape, _still(path), settings.strength))


def ball_points(n=96):
    """Points spread evenly over the unit ball"""
    k = np.arange(n) + 0.5
    z, turn = 1 - 2 * k / n, np.pi * (1 + 5 ** 0.5) * k
    return np.stack([np.sqrt(1 - z * z) * np.cos(turn), np.sqrt(1 - z * z) * np.sin(turn), z], 1)


def split_rigid(world):
    """The matrices without their scale and, where they mirror, with the x axis turned round: always a rotation"""
    out = world.copy()
    out[..., :3, :3] /= np.maximum(np.linalg.norm(out[..., :3, :3], axis=-2, keepdims=True), 1e-30)
    out[..., :3, 0] *= np.where(np.linalg.det(out[..., :3, :3]) < 0, -1, 1)[..., None]
    return out


def split(world):
    """(poses, sizes (n_frames, 3)) of (n_frames, 4, 4) matrices"""
    return P.from_matrices(split_rigid(world)), np.linalg.norm(world[:, :3, :3], axis=1)


def _still(path):
    return path[:1] if np.abs(path - path[0]).max() < 1e-4 else path


def mesh_shape(evaluated, world, middle):
    """The collision shape of a mesh in its own frame (its rotation and place taken out, its scale kept): flat ones
    without holes and notches become a thick slab behind the side the model is on, convex ones a hull, all others their triangles"""
    from ..bbcore import engine_rapier
    mesh = evaluated.to_mesh()
    try:
        mesh.calc_loop_triangles()
        points, faces = np.empty(3 * len(mesh.vertices), np.float32), np.empty(3 * len(mesh.loop_triangles), np.int32)
        mesh.vertices.foreach_get("co", points)
        mesh.loop_triangles.foreach_get("vertices", faces)
    finally:
        evaluated.to_mesh_clear()
    if not len(faces):
        return None
    points, faces = points.reshape(-1, 3).astype(float), faces.reshape(-1, 3)
    points = points * np.linalg.norm(world[:3, :3], axis=0)
    if np.linalg.det(world[:3, :3]) < 0:            # what split_rigid takes out of the rotation
        points[:, 0] *= -1
    centre = points.mean(0)
    axes = np.linalg.svd(points - centre, full_matrices=False)[2]
    reach = np.abs((points - centre) @ axes.T).max(0)
    if reach[2] < 0.01:                             # flat, mm
        if _notched(points @ axes[:2].T, faces):    # a slab would fill its holes and notches
            return "MESH", (points, faces)
        normal = axes[2]
        place = split_rigid(world[None])[0]
        if (middle - (place[:3, :3] @ centre + place[:3, 3])) @ (place[:3, :3] @ normal) > 0:
            normal = -normal
        points = _rim(points, axes[:2])
        return "HULL", np.concatenate([points, points + normal * SLAB_MM])
    if len(faces) <= MANY_FACES and _closed(faces):
        try:
            _corners, planes = engine_rapier.hull(points[np.unique(faces)])
        except ValueError:                          # a side with more than 255 corners
            return "MESH", (points, faces)
        middles = points[faces].mean(1)             # on a convex body every face lies in a plane of the hull
        if all(np.abs(middles[k:k + 1000] @ planes[:, :3].T + planes[:, 3]).min(1).max() < 1e-3 * reach.max()
               for k in range(0, len(middles), 1000)):
            return "HULL", points[np.unique(faces)]
    return "MESH", (points, faces)


def _notched(flat, faces):
    """Whether flat faces cover clearly less than the outline around all of them. flat: (n, 2)"""
    a, b, c = (flat[faces[:, k]] for k in range(3))
    covered = np.abs((b - a)[:, 0] * (c - a)[:, 1] - (b - a)[:, 1] * (c - a)[:, 0]).sum() / 2
    rim = []
    order = np.unique(flat[np.unique(faces)], axis=0)
    for way in (order, order[::-1]):                # the lower, then the upper half of the convex outline
        half = []
        for p in way:
            while len(half) > 1 and ((half[-1][0] - half[-2][0]) * (p[1] - half[-2][1])
                                     - (half[-1][1] - half[-2][1]) * (p[0] - half[-2][0])) <= 0:
                half.pop()
            half.append(p)
        rim += half[:-1]
    x, y = np.array(rim).T
    return covered < 0.99 * abs(x @ np.roll(y, -1) - y @ np.roll(x, -1)) / 2


def _rim(points, plane):
    """Of flat points with very many corners only those that lie farthest out in RIM directions. Rapier counts the corners
    of a side of a hull in eight bits, so one with more than 255 is lost without a word"""
    if len(points) <= RIM:
        return points
    turn = np.arange(RIM) * 2 * np.pi / RIM
    out = np.stack([np.cos(turn), np.sin(turn)], 1) @ plane
    return points[np.unique([int((points @ way).argmax()) for way in out])]


def _closed(faces):
    """Every edge has two faces"""
    edges = np.sort(np.concatenate([faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]]), axis=1)
    return bool((np.unique(edges, axis=0, return_counts=True)[1] == 2).all())
