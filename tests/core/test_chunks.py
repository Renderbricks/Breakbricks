import numpy as np
from bbcore.chunks import plan
from bbcore.constants import FROM_START, NEVER

P = np.array([[0, 1], [1, 2], [2, 3]], np.int32)                    # a chain
FIRST = np.array([1, 0, 0, 0], bool)


def frames(*values):
    return np.array(values, np.int64)


def test_chain_breaks_in_two():
    p = plan(4, P, frames(NEVER, 10, NEVER), FIRST, 1, 50)
    assert p.frames.tolist() == [1, 10]
    assert p.labels.tolist() == [[0, 0, 0, 0], [0, 0, 1, 1]]
    assert p.dynamic.tolist() == [[False] * 4, [False, False, True, True]]


def test_no_anchor_means_all_dynamic():
    assert plan(4, P, frames(NEVER, NEVER, NEVER), np.zeros(4, bool), 1, 50).dynamic[0].all()


def test_redundant_break_adds_no_entry():
    triangle = np.array([[0, 1], [0, 2], [1, 2]], np.int32)
    assert plan(3, triangle, frames(5, NEVER, NEVER), np.zeros(3, bool), 1, 50).frames.tolist() == [1]


def test_cut_from_start():
    p = plan(4, P, frames(NEVER, FROM_START, NEVER), FIRST, 1, 50)
    assert p.frames.tolist() == [1] and p.labels[0].tolist() == [0, 0, 1, 1]


def test_break_on_the_first_frame_is_open_from_the_first_frame():
    p = plan(4, P, frames(NEVER, 1, NEVER), FIRST, 1, 50)
    assert p.frames.tolist() == [1] and p.labels[0].tolist() == [0, 0, 1, 1]


def test_break_after_frame_end_is_ignored():
    assert plan(4, P, frames(NEVER, 51, NEVER), FIRST, 1, 50).frames.tolist() == [1]


def test_pair_with_two_rows_holds_until_the_later_one():
    p = plan(2, np.array([[0, 1], [0, 1]], np.int32), frames(5, 9), np.zeros(2, bool), 1, 50)
    assert p.frames.tolist() == [1, 9]


def test_labels_are_numbered_by_smallest_member():
    p = plan(4, np.array([[1, 3], [0, 2]], np.int32), frames(NEVER, NEVER), np.zeros(4, bool), 1, 50)
    assert p.labels[0].tolist() == [0, 1, 0, 1]


def test_an_anchor_can_be_released():
    """A group's anchor may end at a frame: from then on its chunk falls"""
    p = plan(4, P, frames(NEVER, NEVER, NEVER), FIRST, 1, 50, anchor_until=frames(20, 0, 0, 0))
    assert p.frames.tolist() == [1, 20] and p.dynamic.tolist() == [[False] * 4, [True] * 4]


def test_big_model_is_fast():
    import time
    rng = np.random.default_rng(1)
    pairs = np.sort(rng.integers(0, 7000, (20000, 2)), axis=1)
    pairs = pairs[pairs[:, 0] < pairs[:, 1]]
    start = time.time()
    p = plan(7000, pairs, rng.integers(1, 200, len(pairs)), np.zeros(7000, bool), 1, 250)
    assert len(p.frames) > 100 and time.time() - start < 5
