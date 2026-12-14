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


def test_pile_is_frozen_on_its_end_pose():
    x = np.r_[np.linspace(0, 200, 20), 200 + 0.02 * (np.arange(40) % 2)]
    p = track(x)
    r = rest_frame(p, R, S)[0]
    assert 18 <= r <= 21
    out = fixed(p)
    assert (out[r + 1:] == p[-1]).all() and (out[:r] == p[:r]).all()


def test_creep_below_the_threshold_still_ends_on_the_end_pose():
    """0.04 mm per frame over 100 frames is 4 mm: freezing at the start of the rest would leave the part floating"""
    p = track(np.r_[np.linspace(0, 200, 20), 200 + 0.04 * np.arange(1, 101)])
    out = fixed(p)
    assert (out[-1] == p[-1]).all()
    v = path(out)
    assert (v[40:] == 0).all() and v[20:].max() <= 0.5 + 1e-3


def test_calm_before_a_later_hit_does_not_tremble():
    noise = 0.02 * (np.arange(30) % 2)
    p = track(np.r_[noise, np.linspace(0, 100, 20), 100 + noise, np.linspace(100, 200, 20), 200 + noise])
    v = path(fixed(p))
    assert (v[2:26] == 0).all() and (v[53:76] == 0).all() and (v[103:] == 0).all()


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


def slide_settings(slide):
    return RepairSettings(still_mm=0.5, rest_mm=0.05, rest_frames=6, slide_mm=2.0, slide=slide)


def frames_until_rest(p):
    return int(np.nonzero(path(p))[0].max()) + 1


def test_slide_half_takes_half_the_time():
    p = slide_track()
    loose = RepairSettings(still_mm=0.5, rest_mm=0.05, rest_frames=6, slide_mm=4.0, slide=0.5)    # no speed limit in the way
    full = frames_until_rest(fixed(p)) - 10
    assert abs(frames_until_rest(fixed(p, loose)) - 10 - full / 2) <= 1


def test_slide_always_ends_where_the_simulation_ended():
    p = slide_track()
    for share in (1.0, 0.5, 0.0):
        assert (fixed(p, slide_settings(share))[-1] == p[-1]).all()


def test_slide_zero_never_gets_faster_than_the_slide_limit():
    v = path(fixed(slide_track(), slide_settings(0.0)))
    assert v[10:].max() <= 2.0 * 1.1


def test_slide_never_goes_backwards():
    out = fixed(slide_track(), slide_settings(0.3))
    assert (np.diff(out[10:41, 0, 0]) >= -0.011).all()


def test_input_array_is_not_modified():
    p = slide_track()
    before = p.copy()
    fixed(p, slide_settings(0.3))
    assert (p == before).all()


def test_a_jammed_part_that_trembles_is_held():
    """Trembling by 2 mm without getting anywhere is no motion, however fast (measured on Miku: 33 mm of travel in a
    second, 0.6 mm of way)"""
    shake = 1.0 * np.sin(np.arange(80) * 2.3)
    p = track(np.r_[np.linspace(0, 200, 20), 200 + shake])
    assert rest_frame(p, R, S)[0] <= 26
    v = path(fixed(p))
    assert (v[35:] == 0).all() and (fixed(p)[-1] == p[-1]).all()


def test_a_slow_slide_is_no_trembling():
    p = track(np.r_[np.linspace(0, 100, 20), 100 + 0.8 * np.arange(1, 60), np.full(20, 147.2)])
    assert 75 <= rest_frame(p, R, S)[0] <= 78                   # its last 2.5 mm may count as settling


def test_what_still_rolls_slowly_at_the_end_comes_to_rest_there():
    p = track(np.r_[np.linspace(0, 200, 20), 200 + 1.0 * np.arange(1, 81)])
    out = fixed(p)
    v = path(out)
    assert (out[-1] == p[-1]).all() and (v[-S.rest_frames:] == 0).all()
    assert (out[:70] == p[:70]).all() and v[70:].max() < 2.0 and (np.diff(out[:, 0, 0]) >= 0).all()


def test_a_chunk_that_only_settles_does_so_when_it_is_released():
    """Standing for 40 frames, then 0.8 mm of creep: no step at the very end"""
    p = track(np.r_[np.zeros(40), np.linspace(0, 0.8, 60)])
    v = path(fixed(p))
    assert (v[:38] == 0).all() and (v[46:] == 0).all() and (fixed(p)[-1] == p[-1]).all()


def test_nothing_moves_before_the_simulation_moves_it():
    """The first millimetres of a slow start may count as calm, but they must not be played earlier"""
    p = track(np.r_[np.zeros(40), np.cumsum(np.linspace(0.05, 12, 40)), np.full(20, 241.0)])
    out = fixed(p)
    assert (out[:40] == p[0]).all() and (out[-1] == p[-1]).all()
    assert path(out).max() <= path(p).max() + 1


def test_a_part_that_only_slides_starts_when_the_simulation_starts_it():
    p = track(np.r_[np.zeros(50), np.cumsum(np.linspace(1.5, 0.2, 40)), np.full(20, 34.0)])
    out = fixed(p, slide_settings(0.3))
    assert (out[:50] == p[0]).all() and (out[-1] == p[-1]).all() and frames_until_rest(out) < frames_until_rest(p)
