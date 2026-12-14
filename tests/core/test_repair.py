import numpy as np
from bbcore import poses
from bbcore.repair import RepairSettings, repair, rest_frame

S = RepairSettings(still_mm=0.5, rest_mm=0.05, rest_frames=6, slide_mm=2.0, slide=1.0)
R = np.array([10.0])


def track(x):
    """One part moving along x: (frames, 1, 7)"""
    p = np.zeros((len(x), 1, 7), np.float32)
    p[:, 0, 0] = x
    p[:, 0, 3] = 1
    return p


def slide_track():
    """Falls fast for 10 frames, slides 20 mm with falling speed, rests with noise"""
    fast = np.cumsum(np.full(10, 12.0))
    v = np.linspace(1.9, 0.1, 20)
    v *= 20.0 / v.sum()
    slide = fast[-1] + np.cumsum(v)
    noise = slide[-1] + 0.01 * (np.arange(30) % 2)
    return track(np.r_[0.0, fast, slide, noise])


def path(p):
    return poses.travel(p, R)[:, 0]


def fixed(p, s=S):
    rest = p[0]
    return repair(p, rest, R, s)


def test_unmoved_part_sits_on_rest_exactly():
    p = track(0.005 * (np.arange(60) % 2))
    rest = track([0.25])[0]
    assert (repair(p, rest, R, S) == rest).all()


def test_pile_is_frozen_after_rest():
    x = np.r_[np.linspace(0, 200, 20), 200 + 0.02 * (np.arange(40) % 2)]
    p = track(x)
    r = rest_frame(p, R, S)[0]
    assert 18 <= r <= 21
    out = fixed(p)
    assert (out[r:] == out[r]).all() and (out[:r] == p[:r]).all()


def test_part_that_never_rests_is_untouched():
    p = track(np.arange(50) * 3.0)
    assert rest_frame(p, R, S)[0] == 50
    assert (fixed(p) == p).all()


def test_short_calm_before_more_motion_is_no_rest():
    x = np.r_[np.linspace(0, 100, 20), np.full(15, 100.0), np.linspace(100, 200, 20), np.full(10, 200.0)]
    assert rest_frame(track(x), R, S)[0] >= 53


def test_slide_one_changes_nothing_before_rest():
    p = slide_track()
    r = rest_frame(p, R, S)[0]
    assert (fixed(p)[:r + 1] == p[:r + 1]).all()


def test_slide_half_halves_the_path():
    p = slide_track()
    out = fixed(p, RepairSettings(0.5, 0.05, 6, 2.0, 0.5))
    assert abs(path(out)[10:].sum() - 0.5 * path(p)[10:30].sum()) < 0.02 * 20


def test_slide_zero_stops_quickly():
    p = slide_track()
    out = fixed(p, RepairSettings(0.5, 0.05, 6, 2.0, 0.0))
    assert path(out)[10:].sum() < 0.25 * path(p)[10:30].sum()


def test_slide_keeps_speed_at_its_start():
    p = slide_track()
    out = fixed(p, RepairSettings(0.5, 0.05, 6, 2.0, 0.5))
    assert abs(path(out)[10] / path(p)[10] - 1) < 0.05


def test_slide_never_goes_backwards():
    out = fixed(slide_track(), RepairSettings(0.5, 0.05, 6, 2.0, 0.3))
    assert (np.diff(out[:, 0, 0]) >= -1e-5).all()


def test_input_array_is_not_modified():
    p = slide_track()
    before = p.copy()
    fixed(p, RepairSettings(0.5, 0.05, 6, 2.0, 0.3))
    assert (p == before).all()
