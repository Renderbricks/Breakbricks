"""The whole way on one shot: the Galaxy Explorer, 250 frames, a pushing ball through the model, the built-in floor."""
import json
import os
import time

import bpy
import measure
import numpy as np
from shot import ball
from test_bake import channels, worlds

from breakbricks.bbcore import poses as P
from breakbricks.bbcore import simulate
from breakbricks.bbcore.flicker import FLICKER_MM
from breakbricks.bl import bake, scene

# twice what _CLAUDE_/runs/261214_s02_real_model case C (19 s preparing, 5.3 s simulating) and 261214_s06_output needed
LIMIT_S = 50
FLOATING = 0.05                 # share of the parts the check of the last frame may mark; measured 2 of 254


def lowest_vertex(ob):
    points = np.empty(3 * len(ob.data.vertices), np.float32)
    ob.data.vertices.foreach_get("co", points)
    world = np.array(ob.matrix_world)
    return float((points.reshape(-1, 3) @ world[2, :3]).min() + world[2, 3])


def test_acceptance(raw, zmbx):
    case = raw
    case.settings.zmbx_path = zmbx
    original = [channels(ob) for ob in scene.find_parts(case.empty)[0]]
    start = time.time()
    assert bpy.ops.breakbricks.prepare() == {"FINISHED"}
    ball(case)
    bpy.context.scene.frame_end = 250
    assert bpy.ops.breakbricks.simulate() == {"FINISHED"}
    seconds = time.time() - start
    preview = json.loads(case.settings.preview)
    prepared = scene.load(case.empty)
    happened = simulate.load_raw(os.path.join(case.files, "raw.npz")).plan
    labels, dynamic = happened.labels, happened.dynamic
    world = worlds(case, range(1, 251))
    scale = prepared.mm

    # 1 before the first break every part is on its place
    first = preview["first"]
    early = np.abs(world[:first] - world[0]).max((2, 3))
    assert first > 5 and early.max() == 0, (np.argwhere(early > 0)[:8].tolist(), early.max() * scale)
    assert (world[:first] == world[0]).all()
    assert np.abs(world[0] - prepared.rest_world).max() < 1e-6
    # 2 anchored parts never move
    held = ~dynamic.any(0)
    assert held.sum() > 0 and (world[:, held] == world[0, held]).all()
    # 3 parts came off, some of them as a piece
    sizes = np.bincount(labels[-1][dynamic[-1]])
    assert dynamic[-1].sum() > 50 and sizes.max() >= 2
    # 4 at the end nothing trembles or creeps: the last second and a half is still, bit for bit
    assert (world[-36:] == world[-1]).all()
    # 5 what lies there lies firmly
    case.activate(case.empty)
    bpy.ops.breakbricks.check_rest()
    floating = sum(ob.select_get() for ob in case.parts)
    assert floating <= FLOATING * 254
    # nothing fell through the floor, nothing flew away
    low = np.array([lowest_vertex(ob) for ob in case.parts]) * scale
    ground = prepared.to_sim[2, 3] + (prepared.shapes.box_min @ np.abs(prepared.to_sim[2, :3])).min()
    # (0.7 mm: the pin of a minifigure's arm is too small for a piece of its own)
    assert low.min() > ground - 0.75 and np.abs(world[-1, :, :2, 3] - world[0, :, :2, 3]).max() * scale < 2000
    # 6 simulate again after a hand edit: that part stays as it was edited
    moved = np.abs(world[-1] - world[0]).max((1, 2)) * scale > 1        # a released part may well stay where it is
    number = int(np.flatnonzero(dynamic[-1] & moved)[0])
    curve = bake.curves_of(case.parts[number])[2]
    curve.keyframe_points[len(curve.keyframe_points) // 2].co.y += 5
    mark = bake.fingerprint(case.parts[number])
    case.activate(case.empty)
    assert bpy.ops.breakbricks.simulate() == {"FINISHED"}
    assert bake.fingerprint(case.parts[number]) == mark and case.parts[number][bake.LOCKED]
    # 7 the original comes back, bit for bit
    assert bpy.ops.breakbricks.restore(hand=True) == {"FINISHED"}
    assert [channels(ob) for ob in case.parts] == original
    # 8 (the saved file plays without the add-on) is test_bake.py
    # 9 the time
    raw_poses = simulate.load_raw(os.path.join(case.files, "raw.npz")).poses
    travel = P.travel(raw_poses, prepared.shapes.radius)
    print(f"\nACCEPTANCE {seconds:.1f} s, {int(dynamic[-1].sum())} parts off in {int((sizes > 0).sum())} pieces, "
          f"biggest {int(sizes.max())}, frames {first} to {preview['last']}, floating {floating}, "
          f"lowest {low.min() - ground:.2f} mm, raw still moving {int((travel[-48:].max(0) > 0.2).sum())}")
    assert seconds < LIMIT_S


def test_calm_and_nothing_stuck_whatever_the_way(case):
    """Four slightly different ways of the ball, because a single run says little. Measured 14.12.2026 over eight ways:
    no flicker, 1 pair of strangers, 123 parts moved, 17 s; 0.1.0 had 523 flickering part-frames and 22 pairs"""
    control = ball(case)
    bpy.context.scene.frame_end = 250
    curves = bake.curves_of(control)
    keys = [[key.co.y for key in curve.keyframe_points] for curve in curves]
    rows = []
    for seed in range(4):
        shift = np.random.default_rng(seed).uniform(-0.6, 0.6, 3) / 1000 if seed else np.zeros(3)
        for curve in curves:
            for key, value in zip(curve.keyframe_points, keys[curve.array_index], strict=True):
                key.co.y = value + shift[curve.array_index]
            curve.update()
        case.activate(case.empty)
        start = time.time()
        assert bpy.ops.breakbricks.simulate() == {"FINISHED"}
        seconds = time.time() - start
        prepared, world = scene.load(case.empty), worlds(case, range(1, 251))
        shaking = measure.flicker_steps(world, case.parts, prepared.mm) > FLICKER_MM
        moved = np.linalg.norm(world[-1, :, :3, 3] - world[0, :, :3, 3], axis=1) * prepared.mm > 15
        rows.append((shaking.sum(), shaking[73:].sum(), len(measure.stranger_overlaps(case, prepared, world)),
                     moved.sum(), seconds))
        print(f"\nWAY {seed}: flicker {rows[-1][0]}, strangers {rows[-1][2]}, moved {rows[-1][3]}, {seconds:.1f} s")
    flickers, late, strangers, moved, seconds = np.mean(rows, 0)
    assert flickers <= 15 and late == 0 and strangers <= 3 and moved >= 110
    assert min(row[-1] for row in rows) < 20                # the fastest one: the computer may have other work to do
