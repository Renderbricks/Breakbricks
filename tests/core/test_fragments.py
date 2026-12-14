import numpy as np
from bbcore import fragments


def chain(n, step=8.0):
    return np.stack([np.arange(n - 1), np.arange(1, n)], 1), np.c_[np.arange(n) * step, np.zeros((n, 2))]


def test_fragments_are_neighbours():
    pairs, centre = chain(20)
    out = fragments.fragments(20, pairs, centre, 5, 0, np.arange(20))
    assert len(set(out.tolist())) == 4 and (np.diff(out) != 0).sum() == 3       # four runs
    assert (fragments.fragments(20, pairs, centre, 5, 0, np.arange(20)) == out).all()


def test_groups_are_never_divided():
    pairs, centre = chain(20)
    whole = fragments.joined(20, pairs, np.arange(3, 9))        # parts 3 to 9
    assert len(set(whole[3:10].tolist())) == 1 and len(set(whole.tolist())) == 14
    out = fragments.fragments(20, pairs, centre, 5, 0, whole)
    assert len(set(out[3:10].tolist())) == 1
    for w, n in ((np.arange(20), 20), (whole, 14)):
        assert len(set(fragments.fragments(20, pairs, centre, 1, 0, w).tolist())) == n


def test_what_hangs_on_nothing_is_a_fragment():
    pairs, centre = chain(11)
    pairs = pairs[pairs[:, 0] != 5][:8]                         # 0..5, 6..9, and 10 alone, with two more
    out = fragments.fragments(13, pairs, np.r_[centre, centre[:2] + 500], 100, 0, np.arange(13))
    assert (out >= 0).all() and len(set(out.tolist())) == 5


def test_units_that_hold_one_of_these():
    assert fragments.holding([0, 1, 1, 2], [False, False, True, False]).tolist() == [False, True, True, False]


def test_of_what_stands_only_the_group_that_is_hit_leaves():
    unit = fragments.units([0, 0, 0, 1, 1], [0, 1, 1, 2, 3], [True, False, False, False, False])
    assert unit[1] == unit[2] != unit[0] and unit[3] == unit[4] and len(set(unit.tolist())) == 3
