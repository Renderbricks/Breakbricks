import numpy as np
from bbcore import flicker as F
from bbcore import poses
from bbcore.repair import RepairSettings, repair

SHAKY = np.array([0, 1, 2, 3, 2.6, 3, 2.6, 3, 3.5, 4, 4.5])


def tracks(*x):
    p = np.zeros((len(x[0]), len(x), 7))
    p[:, :, 0] = np.stack(x, 1)
    p[:, :, 3] = 1
    return p


def record(p, labels=None, dynamic=True, fixed=()):
    frames, n = p.shape[:2]
    out = F.Record(np.tile(np.zeros(n, int) if labels is None else labels, (frames, 1)),
                   np.full((frames, n), dynamic), np.zeros((n, 1, 3)), np.zeros(n, bool))
    out.fixed[list(fixed)] = True
    return out


def seen(p, r):
    return F.flicker(F.corner_paths(p, r.corners))


def test_flicker_is_turning_back_twice():
    p = tracks(SHAKY)
    assert np.allclose(seen(p, record(p))[:, 0], [0, 0, 0.4, 0.4, 0.4, 0, 0, 0])
    bounce = tracks(np.r_[np.arange(5), np.arange(5, 0, -1)].astype(float))
    assert seen(bounce, record(bounce)).max() == 0


def test_one_round_takes_it_out():
    p = tracks(SHAKY)
    out = F.smooth(p, record(p), rounds=1)
    assert np.allclose(out[3:7, 0, 0], [2.65, 2.8, 2.8, 2.8]) and seen(out, record(p)).max() == 0
    keep = [0, 1, 2, 7, 8, 9, 10]
    assert (out[keep] == p[keep]).all() and (p[:, 0, 0] == SHAKY).all()


def test_a_chunk_is_smoothed_alike():
    p = tracks(SHAKY, np.arange(11) * 1.0)
    changed = (F.smooth(p, record(p)) != p).any(2)
    still = (F.smooth(p, record(p, labels=[0, 1])) != p).any(2)
    assert changed[:, 0].any() and still[:, 0].any() and not still[:, 1].any()
    bent = tracks(SHAKY, np.arange(11) ** 2 / 10)               # a curve: averaging shows
    changed = (F.smooth(bent, record(bent), rounds=1) != bent).any(2)
    assert changed[3:7].all() and not changed[[0, 1, 2, 7, 8, 9, 10]].any()
    assert (F.smooth(bent, record(bent, fixed=[1]))[:, 1] == bent[:, 1]).all()


def test_a_resting_part_of_a_shaking_chunk_stays_bit_for_bit():
    p = tracks(SHAKY, np.full(11, 7.1)).astype(np.float32)
    p[:, 1, 3:] = np.array([0.3, 0.5, 0.1, 0.8], np.float32) / np.float32(np.sqrt(0.99))
    assert (F.smooth(p, record(p))[:, 1] == p[:, 1]).all()


def test_what_stands_and_the_last_frame_stay():
    p = tracks(SHAKY)
    r = record(p)
    r.dynamic[3:7] = False
    assert (F.smooth(p, r) == p).all()
    end = tracks(SHAKY[:8])
    assert (F.smooth(end, record(end))[[0, -1]] == end[[0, -1]]).all()


def test_a_turning_chunk_keeps_its_size():
    turn = 0.05 * np.arange(11)
    q = np.stack([np.cos(turn / 2), 0 * turn, 0 * turn, np.sin(turn / 2)], 1)
    p = np.zeros((11, 2, 7))
    p[:, :, 3:] = q[:, None]
    p[:, :, 0] = SHAKY[:, None]
    p[:, 1, :3] += poses.rotate(q, np.array([[20.0, 0, 0]]))
    out = F.smooth(p, record(p))
    assert (out != p).any() and seen(out, record(p)).max() <= F.SMOOTH_MM
    assert np.abs(np.linalg.norm(out[:, 1, :3] - out[:, 0, :3], axis=1) - 20).max() < 0.05


def spinning(step, fall=8.5, frames=20):
    """Two parts, 16 mm apart, in a chunk that turns by step per frame and falls"""
    turn = step * np.arange(frames)
    q = np.stack([np.cos(turn / 2), 0 * turn, 0 * turn, np.sin(turn / 2)], 1)
    p = np.zeros((frames, 2, 7))
    p[:, :, 3:] = q[:, None]
    for i, side in enumerate((-8.0, 8.0)):
        p[:, i, :3] = poses.rotate(q, np.array([[side, 0, 0]]))
    p[:, :, 2] -= fall * np.arange(frames)[:, None] ** 2
    return p


def test_a_fast_spin_is_no_flicker():
    for step in (0.5, 1.5, 2.5, 3.1):
        p = spinning(step)
        r = record(p)
        r = F.Record(r.labels, r.dynamic, np.array([[[-4.0, 0, 0], [4, 0, 0]]] * 2), r.fixed)
        assert (F.smooth(p, r) == p).all(), step


def test_a_shaking_chunk_keeps_its_shape_whatever_its_spin():
    for step in (0.2, 0.8, 1.4):
        p = spinning(step, fall=0)
        p[8:14, :, 0] += (3.0 * (-1.0) ** np.arange(6))[:, None]
        out = F.smooth(p, record(p))
        assert (out != p).any()
        was, now = (poses.relative(x[:, 0], x[:, 1]) for x in (p, out))
        assert np.abs(was - now).max() < 1e-9, step


def test_what_shakes_alone_in_its_chunk():
    """After the repair a part may shake against its chunk: moving the chunk as one body cannot take that out"""
    p = tracks(SHAKY, 20 + np.arange(11) * 0.4, 40 + np.arange(11) * 0.4, 60 + np.arange(11) * 0.4)
    out = F.smooth(p, record(p))
    assert seen(out, record(p)).max() <= F.SMOOTH_MM


def test_repair_smooths_where_it_has_a_record():
    p = tracks(np.r_[SHAKY, 5 + np.arange(20) * 1.0]).astype(np.float32)
    s, radius = RepairSettings(), np.array([10.0])
    plain, calm = repair(p, p[0], radius, s), repair(p, p[0], radius, s, record(p))
    assert seen(plain.astype(float), record(p)).max() > 0.3 > F.SMOOTH_MM >= seen(calm.astype(float), record(p)).max()
    assert (calm[-1] == p[-1]).all() and calm.dtype == np.float32
    assert (repair(p, p[0], radius, RepairSettings(smooth=False), record(p)) == plain).all()
