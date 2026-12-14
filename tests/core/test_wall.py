"""Stage C: a ball through a small wall, from the fragments to the repaired poses, without Blender or a model file."""
from dataclasses import replace

import numpy as np
import pytest
from bbcore import bonds, chunks, flicker, fragments, nesting, schedule
from bbcore import engine_rapier as engine
from bbcore import poses as P
from bbcore import simulate as S
from bbcore.constants import NEVER, EngineSettings
from bbcore.pieces import surface_samples
from bbcore.repair import RepairSettings, repair

pytestmark = pytest.mark.engine
HALF = np.array([15.9, 7.9, 4.8])
CORNERS = np.array([[x, y, z] for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)], float)
BRICK = (CORNERS * (HALF - 0.05)).astype(np.float32)
STUDS = np.array([[x, y, 4.8, 0, 0, 1] for x in (-12, -4, 4, 12) for y in (-4, 4)], np.float32)
FRAMES, BALL = 120, 12.0
LEAVES = 33                 # frame in which the ball is through


def wall(courses=5, across=4):
    """Places of 2 x 4 bricks in running bond"""
    return np.array([[32.0 * k + 16 * (c % 2), 0, 4.8 + 9.6 * c] for c in range(courses) for k in range(across)])


def broken(seed):
    """(job, poses, repaired poses, bonds) with the ball's way a little different for every seed"""
    places = wall()
    n = len(places)
    rest = np.c_[places, np.tile([1.0, 0, 0, 0], (n, 1))]
    solid = [BRICK + at for at in places]
    walls = [engine.hull(piece)[1] for piece in solid]
    stud = np.concatenate([STUDS + np.r_[at, 0, 0, 0] for at in places])
    low, high = np.array([p.min(0) for p in solid]), np.array([p.max(0) for p in solid])
    cover = nesting.covers(stud, np.repeat(np.arange(n), 8), walls, np.arange(n), low, high)
    pairs = np.unique(np.sort(cover[:, [0, 2]], axis=1), axis=0)
    held = places[:, 2] < 5
    shift = np.random.default_rng(seed).uniform(-0.6, 0.6, 3) if seed else np.zeros(3)
    way = np.zeros((FRAMES, 3)) + [56, 0, 26]
    way[:, 1] = np.interp(np.arange(FRAMES), [2, LEAVES - 1], [-30, 30])
    way += shift
    world = np.tile(np.diag([BALL, BALL, BALL, 1.0]), (FRAMES, 1, 1))
    world[:, :3, 3] = way
    unit = fragments.units(fragments.fragments(n, pairs, places, 5, 0, np.arange(n)), np.arange(n), held)
    skin = surface_samples([BRICK], engine)
    samples, first = np.concatenate([skin + at for at in places]), np.arange(n + 1) * len(skin)
    radius = np.full(n, np.linalg.norm(HALF))
    hit = schedule.hit_frames(samples, first, places, radius, [schedule.Volume("SPHERE", world, push=True)], 1)
    never = np.full(len(pairs), NEVER)
    frame = schedule.break_frames(pairs, never, hit, unit, np.zeros(len(pairs), bool))
    breaks = replace(bonds.known(n, pairs, frame, held), unit=unit, yields=~held, hold_n=10.0)
    ball = S.Collider(("BALL", np.array([BALL])), np.c_[way, np.tile([1.0, 0, 0, 0], (FRAMES, 1))], 100.0)
    floor = S.Collider(("BOX", np.array([2000.0, 2000, 500])), np.array([[0, 0, -500.0, 1, 0, 0, 0]]))
    job = S.Setup(1, FRAMES, 24.0, 40, 1.0, np.array([0, 0, -9810.0]), 0.5, rest, [[BRICK]] * n, [STUDS] * n,
                  np.empty((0, 2), np.int32), np.full(n, -1), cover, rest, np.full(n, 2.18), [ball, floor], {})
    settings, state = EngineSettings(), bonds.Bonds(breaks, 1)
    out, _ = S.run(job, state, engine.RapierEngine(settings, job.gravity, 1 / 960, job.friction))
    record = flicker.Record(*chunks.per_frame(state.plan(), 1, FRAMES), np.tile(CORNERS * HALF, (n, 1, 1)),
                            np.zeros(n, bool))
    return job, out, repair(out, rest.astype(np.float32), radius, RepairSettings(), record), state, record


def test_a_ball_through_a_wall():
    moved, shaking = [], []
    for seed in range(4):
        job, raw, out, state, record = broken(seed)
        held = job.rest[:, 2] < 5
        assert (out[:, held] == job.rest[held].astype(np.float32)).all()
        seen = flicker.flicker(flicker.corner_paths(out.astype(float), record.corners)) > flicker.FLICKER_MM
        shaking.append(seen.sum())
        assert seen[LEAVES + 15:].sum() == 0
        corners = [P.rotate(pose[None, 3:], BRICK) + pose[:3] for pose in out[-1].astype(float)]
        assert min(c[:, 2].min() for c in corners) > -0.5                       # nothing below the floor
        pairs, depth, _ = engine.contacts(corners, 0.0)
        known = {tuple(pair) for pair in state.breaks.pairs.tolist()}
        stuck = [pair for pair in pairs[depth > 0.5].tolist() if tuple(pair) not in known]
        assert not stuck, stuck
        moved.append((np.linalg.norm(out[-1, :, :3] - job.rest[:, :3], axis=1) > 15).sum())
    assert np.mean(moved) >= 7.5 and sum(shaking) <= 4          # measured 14.12.2026: 10 of 20 bricks, no flicker
