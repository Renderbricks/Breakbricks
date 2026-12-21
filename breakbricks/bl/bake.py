"""Write poses as keyframes onto the original parts, and take them off again.

One Action "BB <model>" holds a slot per moving part, with keys only while the part moves. What the user has keyed or
locked is never overwritten: a fingerprint of the curves as Breakbricks wrote them tells whose they are."""
import hashlib
import json
import os
import uuid
from dataclasses import dataclass, replace

import bpy
import numpy as np
from mathutils import Quaternion

from ..bbcore import poses as P
from ..bbcore import chunks, flicker, repair, simulate
from . import scene
from .job import State, UserError

LOCKED, MARK = "bb_locked", "bb_fingerprint"
OURS = "breakbricks"                    # on an Action we made; copies of it carry it too
RUN = "bb_run"                          # on the Empty: the simulation its keys come from
CHANNELS = [("location", k) for k in range(3)] + [("rotation_quaternion", k) for k in range(4)]


@dataclass
class WriteReport:
    written: int            # parts with keys now
    kept_hand: list         # numbers of parts whose curves turned out to be edited by hand: they are locked now
    locked: list            # numbers of all parts that were left alone


def curves_of(ob):
    """The F-curves that animate an object"""
    data = ob.animation_data
    if data is None or data.action is None or data.action_slot is None:
        return []
    action, slot = data.action, data.action_slot
    return [curve for layer in action.layers for strip in layer.strips
            for bag in [strip.channelbag(slot)] if bag for curve in bag.fcurves]


def fingerprint(ob):
    """Hash over all keys of an object's curves. Handles are left out: they only count where the interpolation is no
    longer ours, and that is in it"""
    digest = hashlib.sha1()
    for curve in curves_of(ob):
        points = curve.keyframe_points
        values = np.empty(2 * len(points), np.float32)
        points.foreach_get("co", values)
        kinds = np.empty(len(points), np.int32)
        points.foreach_get("interpolation", kinds)
        digest.update(f"{curve.data_path}[{curve.array_index}]{len(curve.modifiers)}{curve.mute}{curve.extrapolation}"
                      .encode())
        digest.update(values.tobytes() + kinds.tobytes())
    return digest.hexdigest()


def is_hand(ob):
    """Locked, or animated by something else than Breakbricks"""
    if ob.get(LOCKED):
        return True
    if not scene.animated(ob):
        return False
    data = ob.animation_data
    return bool(data.drivers or data.nla_tracks) or ob.get(MARK) != fingerprint(ob)


def hand_layer(objects):
    """(n,) bool: which of a model's parts lead the simulation instead of following it. What carries such a part is one
    too, or it would drag it along"""
    hand = {ob for ob in objects if is_hand(ob)}
    for ob in list(hand):
        while ob.parent is not None:
            ob = ob.parent
            hand.add(ob)
    return np.array([ob in hand for ob in objects], bool)


def our_action(empty):
    """The Action of ours that only parts of this model use, or None. A copied model may still share the one of the
    original, so nothing but the use tells whose it is"""
    family = {empty, *scene.below(empty)}
    for ob in scene.below(empty):
        action = ob.animation_data.action if ob.animation_data else None
        if action is not None and OURS in action:
            if all(user in family for slot in action.slots for user in slot.users()):
                return action
    return None


def clear(objects):
    """Take our keys off these parts and put them back to rest. What others still use of our Actions - locked parts, a
    copy of the model - stays"""
    freed = {}                                                      # Action -> slots
    for ob in objects:
        if MARK in ob:
            data = ob.animation_data
            if data is not None and data.action is not None and OURS in data.action and data.action_slot is not None:
                freed.setdefault(data.action, set()).add(data.action_slot.handle)
            ob.animation_data_clear()
            del ob[MARK]
        if scene.REST in ob:
            scene.put_to_rest(ob)
            del ob[scene.REST]                                      # from here on it stands where the artist puts it
    for action, handles in freed.items():
        unused = [slot for slot in action.slots if not slot.users()]
        if len(unused) == len(action.slots):
            bpy.data.actions.remove(action)
            continue
        for slot in unused:
            if slot.handle in handles:
                action.slots.remove(slot)


def carriers(prepared):
    """Per part: the number of the part it hangs below, -1 for none, and where its parent is below that part or, for
    none, below the model's Empty; None: the Empty is its parent"""
    numbers = {ob: number for number, ob in enumerate(prepared.objects)}
    carrier, way = np.full(len(numbers), -1), []
    for number, ob in enumerate(prepared.objects):
        above = scene.above(ob, prepared.empty)
        parent = ob.parent
        while above is not None and parent != prepared.empty:
            if parent in numbers:
                carrier[number] = numbers[parent]
                above = scene.rest_below(parent, prepared.empty).inverted() @ above
                break
            parent = parent.parent
        way.append(None if above is None else np.array(above))
    return carrier, way


def carried(carrier, moves):
    """moves (..., n) of the parts, and of all that hang below them: what is carried needs keys to stay where it is"""
    out = moves.copy()
    below = np.flatnonzero(carrier >= 0)
    while len(below):
        after = out[..., below] | out[..., carrier[below]]
        if (after == out[..., below]).all():
            break
        out[..., below] = after
    return out


def own_channels(prepared, world, parent):
    """(frames, 7) location and quaternion, per part, so that it stands at world (frames, n, 4, 4). parent: per part the
    world matrix of what it hangs below, (4, 4) or (frames, 4, 4)"""
    frames = len(world)
    out = np.empty((frames, len(prepared.objects), 7))
    for number, ob in enumerate(prepared.objects):
        below = np.linalg.solve(parent[number] @ np.array(ob.matrix_parent_inverse), world[:, number])
        size = np.linalg.norm(below[0, :3, :3], axis=0) * np.sign([a * b for a, b in zip(ob.scale, ob.delta_scale,
                                                                                         strict=True)])
        below[:, :3, :3] /= size
        channels = P.from_matrices(below)
        channels[:, :3] -= np.array(ob.delta_location)
        mode = ob[scene.REST]["mode"] if scene.REST in ob else ob.rotation_mode
        extra = scene.delta_rotation(ob, mode)
        channels[:, 3:] = P.multiply(np.array(extra.conjugated())[None], channels[:, 3:])
        out[:, number] = channels
    return out


def world_of(prepared, poses, numbers):
    """Poses relative to rest (frames, k, 7) -> world matrices of these parts. prepared.to_sim must be the one the
    simulation ran with."""
    centre = prepared.shapes.centre[numbers] @ prepared.to_sim[:3, :3].T + prepared.to_sim[:3, 3]
    poses = poses.astype(float)
    turn = P.matrices(poses)                                        # x -> R (x - centre) + position
    turn[..., :3, 3] = poses[..., :3] - P.rotate(poses[..., 3:], centre[None])
    turn[..., :3, 3] /= prepared.mm                                 # from mm to the scene's units
    return turn @ prepared.rest_world[numbers]


def write(prepared, poses, first):
    """Generator (job.py) that returns a WriteReport. poses: (frames, n, 7) relative to rest; a part whose poses are
    all its rest pose gets no keys."""
    empty, objects, empty_world = prepared.empty, prepared.objects, prepared.empty_world
    hand, own = hand_layer(objects), np.array([is_hand(ob) for ob in objects])
    kept = [n for n, ob in enumerate(objects) if own[n] and not ob.get(LOCKED) and MARK in ob]
    State.no_return = True                                          # from here on Esc would leave half a result
    for n in np.flatnonzero(own):
        objects[n][LOCKED] = True
    clear([ob for n, ob in enumerate(objects) if not hand[n]])
    carrier, way = carriers(prepared)
    step = carried(carrier, (poses[1:] != poses[:-1]).any(-1))      # (frames - 1, n)
    leaves = carried(carrier, (poses != rest_pose(prepared, poses.dtype)).any((0, 2)))
    numbers = np.flatnonzero(~hand & leaves)
    report = WriteReport(len(numbers), kept, np.flatnonzero(hand).tolist())
    if not len(numbers):
        return report
    action = our_action(empty)
    if action is None:
        action = bpy.data.actions.new("BB " + empty.name)
        action[OURS] = 1
        action.layers.new("Breakbricks").strips.new(type="KEYFRAME")
    strip = action.layers[0].strips[0]
    for at in range(0, len(numbers), 50):
        some = numbers[at:at + 50]
        part = replace(prepared, objects=[objects[n] for n in some])
        parent = []
        for n in some:
            holds = empty_world if carrier[n] < 0 else world_of(prepared, poses[:, [carrier[n]]], [carrier[n]])[:, 0]
            parent.append(holds if way[n] is None else holds @ way[n])
        channels = own_channels(part, world_of(prepared, poses[:, some], some), parent).astype(np.float32)
        for k, number in enumerate(some):
            moving = np.flatnonzero(step[:, number])
            a, b = (moving[0], moving[-1] + 1) if len(moving) else (0, 0)
            _key(objects[number], action, strip, first + a, channels[a:b + 1, k])
        yield "Writing keyframes", at + len(some), len(numbers)
    return report


def rest_pose(prepared, kind):
    centre = prepared.shapes.centre @ prepared.to_sim[:3, :3].T + prepared.to_sim[:3, 3]
    return np.concatenate([centre, np.tile([1.0, 0, 0, 0], (len(centre), 1))], 1).astype(kind)


def _key(ob, action, strip, first, channels):
    scene.remember_rest(ob)
    extra = scene.delta_rotation(ob, ob[scene.REST]["mode"])
    ob.rotation_mode, ob.delta_rotation_quaternion = "QUATERNION", extra
    slot = action.slots.new(id_type="OBJECT", name=ob.name)
    data = ob.animation_data_create()
    data.action, data.action_slot = action, slot
    bag = strip.channelbag(slot, ensure=True)
    count = len(channels)
    values = np.empty((count, 2), np.float32)
    values[:, 0] = np.arange(first, first + count)
    linear = np.ones(count, np.int32)                               # BEZT_IPO_LIN
    for column, (path, index) in enumerate(CHANNELS):
        curve = bag.fcurves.new(path, index=index)
        values[:, 1] = channels[:, column]
        curve.keyframe_points.add(count)
        curve.keyframe_points.foreach_set("co", values.reshape(-1))
        curve.keyframe_points.foreach_set("interpolation", linear)
        curve.update()
    ob.location, ob.rotation_quaternion = channels[0, :3], Quaternion(channels[0, 3:])
    ob[MARK] = fingerprint(ob)


# -- the raw simulation and its repair ------------------------------------------------------------------------------
def keep_raw_info(prepared, first):
    """What the raw poses belong to: the sim space they were made in, and the state of the scene"""
    run = uuid.uuid4().hex
    with open(os.path.join(prepared.folder, "raw.json"), "w", encoding="utf-8") as handle:
        json.dump({"empty": prepared.empty_world.tolist(), "to_sim": prepared.to_sim.tolist(),
                   "first": first, "run": run}, handle)
    prepared.empty[RUN] = run


def load_raw(prepared):
    """(prepared with the model where it was when the simulation ran, simulate.Raw). The keys are the parts'
    own, below the Empty: where the Empty stands now does not matter to them."""
    try:
        raw = simulate.load_raw(os.path.join(prepared.folder, "raw.npz"))
        with open(os.path.join(prepared.folder, "raw.json"), encoding="utf-8") as handle:
            info = json.load(handle)
    except (OSError, ValueError) as error:
        raise UserError("There is no simulation yet: press Simulate") from error
    if info.get("run") != prepared.empty.get(RUN):
        raise UserError("The simulation beside this file was made in another version of the scene, or was undone: "
                        "press Simulate")
    then = np.array(info["empty"])
    return replace(prepared, empty_world=then, to_sim=np.array(info["to_sim"]),
                   rest_world=then @ np.linalg.solve(prepared.empty_world, prepared.rest_world)), raw


def repair_settings(settings):
    return repair.RepairSettings(still_mm=settings.still_mm, rest_mm=settings.rest_mm, slide=settings.slide,
                                 smooth=settings.smooth)


def record(then, raw):
    """flicker.Record of a simulation. then: as load_raw gives it"""
    to_sim = np.diag([then.mm, then.mm, then.mm, 1.0])
    box = np.array([[[*corner, 1.0] for corner in ob.bound_box] for ob in then.objects])        # its own, not the model's
    corners = np.einsum("pij,pcj->pci", to_sim @ then.rest_world, box)[..., :3] - rest_pose(then, float)[:, None, :3]
    labels, dynamic = chunks.per_frame(raw.plan, raw.frame_start, len(raw.poses))
    return flicker.Record(labels, dynamic, corners, hand_layer(then.objects))


def apply_repair(prepared):
    """Generator that returns a WriteReport: the raw poses, repaired as set, onto the parts"""
    then, raw = load_raw(prepared)
    yield "Repairing", 0, 1
    fixed = repair.repair(raw.poses, rest_pose(then, raw.poses.dtype), prepared.shapes.radius,
                          repair_settings(prepared.empty.breakbricks), record(then, raw))
    return (yield from _write_then(then, fixed, raw))


def _write_then(then, poses, raw):
    report = yield from write(then, poses, raw.frame_start)
    then.empty.breakbricks.result = (f"{report.written} parts move, {len(raw.yielded)} gave way under pressure, "
                                     f"{raw.on_impact.sum()} connections opened on impact, "
                                     f"{len(report.locked)} locked")
    return report


def restore(empty, hand=False):
    """Original transforms back, our keys gone; parts of the hand layer only if hand is set. Returns how many"""
    parts = [ob for ob in scene.below(empty) if scene.ORDINAL in ob]
    parts = [ob for ob, keep in zip(parts, hand_layer(parts), strict=True) if hand or not keep]
    touched = [ob for ob in parts if scene.REST in ob or scene.animated(ob)]
    for ob in touched:
        if scene.REST not in ob and scene.animated(ob):
            continue                            # never ours: its animation is not ours to delete
        if LOCKED in ob:
            del ob[LOCKED]
    clear(touched)
    empty.breakbricks.result = ""
    return len(touched)
