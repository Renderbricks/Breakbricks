"""From the settings and the sampled scene to the break frames and the simulation job."""
import json
from dataclasses import replace

import numpy as np

from ..bbcore import bonds, chunks, fragments, groups, load, schedule, simulate
from ..bbcore.constants import FROM_START, HOLD, KIND, NEVER, RELEASE, EngineSettings
from . import bake
from .sample import SLAB_MM

LOWEST_MM = 1.0                 # parts that reach down this close to the lowest point stand on the ground
FLOOR_MM = 100_000.0            # half the width of the built-in floor
WORDS = {"never": NEVER, "start": FROM_START}
FASTENED = KIND.index("fastened")


def ways_up(scene):
    """{collection: [every way from it up to the scene collection, as tuples, itself first]}"""
    out = {}

    def walk(collection, above):
        way = (collection, *above)
        out.setdefault(collection, []).append(way)
        for child in collection.children:
            walk(child, way)

    walk(scene.collection, ())
    return out


def group_of(context, prepared):
    """(entry number per part or -1, in several groups (n,) bool)"""
    listed = [entry.collection for entry in prepared.empty.breakbricks.groups if entry.collection]
    ways = ways_up(context.scene)
    seen, chains = {}, []
    for ob in prepared.objects:
        held = ob.users_collection
        if held not in seen:
            seen[held] = [way for collection in held for way in ways.get(collection, ())]
        chains.append(seen[held])
    return groups.assign(chains, listed)


def entries(prepared):
    return [entry for entry in prepared.empty.breakbricks.groups if entry.collection]


def lowest(prepared):
    """(n,) the lowest point of every part in sim space, mm"""
    return prepared.shapes.lowest(prepared.to_sim)


def overrides(empty):
    """(pairs fastened by hand [[i, j]], {(i, j): break frame set by hand})"""
    fastened = [tuple(sorted(pair)) for pair in json.loads(empty.get("bb_fastened") or "[]")]
    frames = {tuple(sorted(e[:2])): WORDS.get(e[2], e[2]) for e in json.loads(empty.get("bb_break") or "[]")}
    return fastened, frames


def used_net(prepared):
    """The connections that count: without the automatic fastening where it is switched off, with the ones by hand"""
    from ..bbcore import net as N
    net, empty = prepared.net, prepared.empty
    keep = np.ones(len(net.pairs), bool) if empty.breakbricks.auto_fasten else net.kind != FASTENED
    net = N.Net(net.n_parts, net.pairs[keep], net.kind[keep], net.count[keep], net.position[keep],
                net.way[keep], net.reason)
    by_hand, _ = overrides(empty)
    if by_hand:
        pairs = np.array(by_hand, np.int32)
        net = N.with_fastened(net, pairs, prepared.shapes.centre[pairs].mean(1))
    return net


def first_move(path, rest):
    """Index of the last frame a hand-animated part is still at rest (0 if it never is); len(path): it stays there"""
    off = np.abs(path - rest).max(1) > 1e-2
    return max(0, int(np.argmax(off)) - 1) if off.any() else len(path)


def plan(context, prepared, sampled, first, last):
    """(net, break frames, anchored, anchor_until, chunks.Plan as far as it is known, bonds.Breaks).

    The rules, the later ones beat the earlier: a control that only releases opens what it touches; one that pushes
    frees the fragment it runs into; Hold groups stay whole; what is set by hand; parts of the hand layer."""
    settings = prepared.empty.breakbricks
    net, n = used_net(prepared), prepared.net.n_parts
    entry, _ = group_of(context, prepared)
    listed = entries(prepared)
    behaviour = np.array([HOLD if e.behaviour == "HOLD" else RELEASE for e in listed] + [RELEASE])[entry]
    held = np.array([e.anchored for e in listed] + [False])[entry]
    if settings.anchor_mode == "LOWEST":
        low = lowest(prepared)
        held |= low <= low.min() + LOWEST_MM
    until = np.full(n, NEVER, np.int64)
    a, b = net.pairs[:, 0], net.pairs[:, 1]
    rest, s = bake.rest_pose(prepared, float), prepared.shapes
    for number, ob in enumerate(prepared.objects):      # parts of the hand layer stand or go their own way
        if bake.is_hand(ob):
            held[number] = True
            if number in sampled.driven:
                until[number] = first + first_move(sampled.driven[number], rest[number])
    turn, at = prepared.to_sim[:3, :3].T, prepared.to_sim[:3, 3]
    by_hand = overrides(prepared.empty)[1]
    named = np.array([tuple(pair) in by_hand for pair in net.pairs.tolist()], bool)
    never = np.array([by_hand.get(tuple(pair)) == NEVER for pair in net.pairs.tolist()], bool)
    firm = ~groups.breakable(behaviour[a], behaviour[b]) | never
    whole = fragments.joined(n, net.pairs, firm)
    unit = fragments.units(fragments.fragments(n, net.pairs, s.centre, settings.fragment_size, settings.fragment_seed,
                                               whole), whole, held)
    touch = schedule.release_frames(net.position @ turn + at, ~firm, sampled.volumes, first)
    on_surface = s.sample_points @ turn + np.repeat(rest[:, :3], np.diff(s.sample_first), 0)
    hit = schedule.hit_frames(on_surface, s.sample_first, rest[:, :3], s.radius, sampled.volumes, first)
    stands = fragments.holding(unit, held)
    frames = schedule.apply_overrides(schedule.break_frames(net.pairs, touch, hit, unit, firm, stands), net.pairs,
                                      by_hand)
    frames = np.minimum(frames, np.minimum(until[a], until[b]))
    breaks = replace(bonds.known(n, net.pairs, frames, held, until), unit=unit, firm=firm | named,
                     yields=~stands & ~fragments.holding(unit, behaviour == HOLD), hold_n=float(settings.hold_n))
    return net, frames, held, until, chunks.plan(n, net.pairs, frames, held, first, last, until), breaks


def job(context, prepared, sampled, first, last):
    """simulate.Setup"""
    settings, scene, s = prepared.empty.breakbricks, context.scene, prepared.shapes
    pieces, studs, rest = s.placed(prepared.to_sim)
    colliders = list(sampled.colliders)
    if settings.floor:
        pose = np.array([[rest[:, 0].mean(), rest[:, 1].mean(), lowest(prepared).min() - SLAB_MM, 1, 0, 0, 0]])
        colliders.append(simulate.Collider(("BOX", np.array([FLOOR_MM, FLOOR_MM, SLAB_MM])), pose))
    return simulate.Setup(first, last, scene.render.fps / scene.render.fps_base, settings.substeps,
                          settings.scale_feel ** -0.5, np.array([0.0, 0.0, -9810.0]), settings.friction, rest, pieces,
                          studs, s.nested, s.colour, s.cover, rest, s.mass, colliders, sampled.driven)


def impact(prepared, net):
    """(load.Joints in sim space, what a stud holds on impact in N) for the slider; (None, 0.0) where nothing breaks"""
    share = prepared.empty.breakbricks.impact / 100
    if share <= 0 or not len(net.pairs):
        return None, 0.0
    joints = load.joints_of(net, prepared.shapes)
    knock, least = load.standards(joints, prepared.shapes.box_min[:, 1])
    return load.turned(replace(joints, least=least), prepared.to_sim), load.hold(share, knock)


def engine_settings():
    return EngineSettings()


def rest_check(setup, breaks, raw, last):
    """A job of one second that starts in the last poses with everything at rest, with the connections that are still
    closed: what falls was floating. last: (n, 7) relative to rest, like all poses"""
    frames = max(2, round(setup.fps))
    colliders = [replace(c, poses=c.poses[-1:]) for c in setup.colliders]
    driven = {part: np.repeat(path[-1:], frames, 0) for part, path in setup.driven.items()}
    held = breaks.anchored & (breaks.anchor_until > setup.frame_end)
    end = bonds.known(len(held), breaks.pairs, np.where(raw.opened_at < NEVER, FROM_START, NEVER), held)
    return replace(setup, frame_start=1, frame_end=frames, time_scale=1.0, rest=np.asarray(last, float),
                   colliders=colliders, driven=driven), end
