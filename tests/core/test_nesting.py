import numpy as np
import pytest
from bbcore import nesting

CORNERS = np.array([[x, y, z] for x in (0, 1) for y in (0, 1) for z in (0, 1)], float)
UP = [0, 1, 0]


def box(size, at=(0, 0, 0)):
    return CORNERS * size + at


def walls(points):
    """Planes of an axis-aligned box"""
    eye = np.eye(3)
    return np.concatenate([np.c_[eye, -points.max(0)], np.c_[-eye, points.min(0)]])


def boxes(pieces):
    return np.array([p.min(0) for p in pieces]), np.array([p.max(0) for p in pieces])


def all_near(n):
    return {p: [q for q in range(n) if q != p] for p in range(n)}


def meet(member, see, a, b):
    return bool(member[a] & see[b] and member[b] & see[a])


def test_a_stud_under_a_brick_is_covered():
    stud = np.array([[4, 9.6, 4, *UP]], float)
    low = box((8, 9.6, 8))
    for x, want in ((0, [[0, 0, 1]]), (20, [])):
        pieces = [low, box((8, 9.6, 8), (x, 9.6, 0))]
        found = nesting.covers(stud, np.array([0]), [walls(p) for p in pieces], np.array([0, 1]), *boxes(pieces))
        assert found.tolist() == want and found.shape[1] == 3


def test_stud_points_follow_foot_and_axis():
    out = nesting.stud_points(np.array([10, 0, 0, 1, 0, 0], float), nesting.STUD_HULL)
    assert out[:, 0].min() == pytest.approx(10 - 0.04) and out[:, 0].max() == pytest.approx(11.75)
    assert np.linalg.norm(out[:, 1:], axis=1).max() == pytest.approx(2.35)
    assert nesting.STUD_RING.shape == (27, 3) and nesting.STUD_HULL.shape == (20, 3)


def test_studs_are_numbered_within_their_part():
    studs = np.array([[4, 9.6, 4, *UP], [4, 9.6, 12, *UP], [4, 19.2, 4, *UP]], float)
    pieces = [box((8, 9.6, 16)), box((8, 9.6, 8), (0, 9.6, 8)), box((8, 9.6, 8), (0, 9.6, 0))]
    found = nesting.covers(studs, np.array([0, 0, 2]), [walls(p) for p in pieces], np.arange(3), *boxes(pieces))
    assert found.tolist() == [[0, 0, 2], [0, 1, 1]]


@pytest.mark.engine
def test_nested_is_what_overlaps_another_part():
    from bbcore import engine_rapier as engine
    pieces = [box((10, 10, 10), at) for at in ((0, 0, 0), (8, 0, 0), (18, 0, 0), (0, 5, 0))]
    part = np.array([0, 1, 2, 0])                               # the last piece belongs to part 0
    assert nesting.nested_pairs(pieces, part, engine).tolist() == [[0, 1]]


def test_one_part_with_many_partners_costs_nothing():
    nested = np.array([[0, k] for k in range(1, 41)])
    colour = nesting.colour(41, nested, all_near(41))
    assert nesting.blind(colour, nested, all_near(41)) == 0
    member, see = nesting.masks(colour, nested)
    for a in range(41):
        for b in range(a + 1, 41):
            assert meet(member, see, a, b) == (a != 0)


def test_too_many_pairs_never_fail_and_are_counted():
    nested = np.arange(80).reshape(-1, 2)
    colour = nesting.colour(80, nested, all_near(80))
    member, see = nesting.masks(colour, nested)
    pairs = {tuple(p) for p in nested.tolist()}
    unseen = sum(not meet(member, see, a, b) for a in range(80) for b in range(a + 1, 80) if (a, b) not in pairs)
    assert not any(meet(member, see, a, b) for a, b in pairs)
    assert unseen == nesting.blind(colour, nested, all_near(80)) > 0
    assert (colour >= 0).all() and colour.max() < nesting.COLOURS


def test_parts_without_partner_have_no_colour_and_meet_all():
    nested = np.array([[1, 2]])
    colour = nesting.colour(4, nested, {1: [2], 2: [1]})
    member, see = nesting.masks(colour, nested)
    assert colour[0] == colour[3] == -1 and member[0] == 1
    assert meet(member, see, 0, 3) and meet(member, see, 0, 1) and not meet(member, see, 1, 2)
    member, see = nesting.masks(colour, nested[:0])             # they have come apart
    assert meet(member, see, 1, 2)


def test_near_is_told_by_the_boxes():
    low = np.array([[0, 0, 0], [100, 0, 0], [45, 0, 0], [0, 0, 0]], float)
    near = nesting.near_parts(low, low + 10, np.array([0, 1, 2]))
    assert near == {0: [2], 1: [], 2: [0]}
    assert nesting.near_parts(low, low + 10, np.array([0, 2]), reach=10) == {0: [], 2: []}


def test_apart():
    a = box((1, 1, 1))
    for x, want in ((0.96, True), (0.8, False), (1.0, True), (3.0, True)):
        b = box((1, 1, 1), (x, 0, 0))
        assert nesting.apart([a], [walls(a)], [b], [walls(b)]) is want
    far = box((1, 1, 1), (5, 0, 0))
    inner = box((1, 1, 1), (0.5, 0, 0))
    assert nesting.apart([a], [walls(a)], [far, inner], [walls(far), walls(inner)]) is False


def test_a_model_without_studs():
    found = nesting.covers(np.empty((0, 6)), np.empty(0, int), [walls(box((8, 3, 8)))], np.array([0]),
                           *boxes([box((8, 3, 8))]))
    assert found.shape == (0, 3)


def test_the_nest_knows_who_still_sits_in_whom():
    a, home = box((10, 10, 10)), np.tile([0, 0, 0, 1.0, 0, 0, 0], (3, 1))
    home[1, 0], home[2, 0] = 8, 16                              # 0 in 1 and 1 in 2, by 2 mm each
    nest = nesting.Nest([[a]] * 3, [[walls(a)]] * 3, [np.empty((0, 6))] * 3, np.array([[0, 1], [1, 2]]),
                        np.full(3, -1), np.empty((0, 3), int), home)
    inside = nest.inside
    assert inside == {(0, 1), (1, 0), (1, 2), (2, 1)} and nest.partners == [{1}, {0, 2}, {1}]
    assert nest.look(home) == ([], [])
    away = home.copy()
    away[2, 0] = 40
    assert nest.look(away) == ([], [1, 2])
    assert nest.inside is inside and inside == {(0, 1), (1, 0)} and nest.partners == [{1}, {0}, set()]
