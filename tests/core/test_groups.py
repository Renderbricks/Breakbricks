import numpy as np
from bbcore.constants import HOLD, RELEASE
from bbcore.groups import assign, breakable


def test_innermost_listed_collection_wins():
    entry, conflict = assign([[["Roof", "House", "Scene"]]], ["House", "Roof"])
    assert entry.tolist() == [1] and not conflict[0]


def test_unlisted_inherits_from_outside():
    assert assign([[["Detail", "House"]]], ["House"])[0].tolist() == [0]


def test_overlap_first_in_list_wins_and_is_flagged():
    entry, conflict = assign([[["A"], ["B"]]], ["B", "A"])
    assert entry.tolist() == [0] and conflict[0]


def test_part_in_no_listed_collection():
    entry, conflict = assign([[["X", "Scene"]]], ["A"])
    assert entry.tolist() == [-1] and not conflict[0]


def test_only_hold_on_both_sides_never_breaks():
    a, b = np.array([RELEASE, HOLD, HOLD]), np.array([HOLD, HOLD, RELEASE])
    assert breakable(a, b).tolist() == [True, False, True]
