import numpy as np
from bbcore import chunks
from bbcore.bonds import Bonds, known
from bbcore.constants import FROM_START, NEVER

CHAIN = np.array([[0, 1], [1, 2]], np.int32)


def held(n, *parts):
    out = np.zeros(n, bool)
    out[list(parts)] = True
    return out


def test_a_row_opens_at_its_frame():
    bonds = Bonds(known(3, CHAIN, np.array([NEVER, 30]), held(3, 0)), 1)
    assert not bonds.due(29) and bonds.due(30) and not bonds.due(30)
    labels, dynamic = bonds.groups(30)
    assert labels.tolist() == [0, 0, 2 - 1] and dynamic.tolist() == [False, False, True]
    assert bonds.opened_at.tolist() == [NEVER, 30]


def test_an_ending_anchor_is_due_without_any_row():
    bonds = Bonds(known(2, np.empty((0, 2), np.int32), [], held(2, 0), np.array([20, 0])), 1)
    assert not bonds.due(19) and bonds.due(20)
    assert bonds.groups(20)[1].tolist() == [True, True]


def test_the_record_equals_the_plan_made_in_advance():
    rng = np.random.default_rng(3)
    pairs = np.sort(rng.integers(0, 40, (80, 2)), axis=1).astype(np.int32)
    pairs = pairs[pairs[:, 0] < pairs[:, 1]]
    frame = np.where(rng.random(len(pairs)) < 0.3, NEVER, rng.integers(1, 61, len(pairs)))
    frame[0] = FROM_START
    until = np.full(40, NEVER)
    until[5] = 20
    anchored = held(40, 5, 17, 30)
    bonds = Bonds(known(40, pairs, frame, anchored, until), 1)
    for k in range(1, 61):
        if bonds.due(k) or k == 1:
            bonds.groups(k)
    was, now = chunks.plan(40, pairs, frame, anchored, 1, 60, until), bonds.plan()
    for name in ("frames", "labels", "dynamic"):
        a, b = getattr(was, name), getattr(now, name)
        assert a.dtype == b.dtype and a.shape == b.shape and (a == b).all(), name


def test_two_groupings_of_one_frame_leave_one_row():
    bonds = Bonds(known(3, CHAIN, np.array([NEVER, NEVER]), held(3, 0)), 1)
    bonds.groups(1)
    bonds.open[1] = True
    bonds.groups(1)
    plan = bonds.plan()
    assert plan.frames.tolist() == [1] and plan.dynamic.tolist() == [[False, False, True]]


def test_per_frame_gives_the_chunks_on_the_way_to_a_pose():
    plan = chunks.plan(3, CHAIN, np.array([NEVER, 30]), held(3, 0), 1, 40)
    labels, dynamic = chunks.per_frame(plan, 1, 40)
    assert labels.shape == (40, 3) and (labels[:30] == 0).all() and not dynamic[:30].any()
    assert (labels[30:] == [0, 0, 1]).all() and (dynamic[30:] == [False, False, True]).all()
