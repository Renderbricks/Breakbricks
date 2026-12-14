"""Collections as groups: which rule counts for which part."""
import numpy as np

from .constants import HOLD


def assign(chains, listed):
    """chains[p]: for every way from a collection holding part p up to the scene, the collections on it, innermost
    first. listed: the collections of the panel's list, top first.
    Returns entry (n,), index into listed or -1, and conflict (n,): the ways lead to different entries - then the one
    higher in the list counts."""
    place = {key: k for k, key in enumerate(listed)}
    entry, conflict = np.full(len(chains), -1, np.int32), np.zeros(len(chains), bool)
    for p, ways in enumerate(chains):
        found = {next((place[key] for key in way if key in place), None) for way in ways} - {None}
        if found:
            entry[p], conflict[p] = min(found), len(found) > 1
    return entry, conflict


def breakable(behaviour_a, behaviour_b):
    """Per connection: the side that gives way decides, only two sides that hold never part"""
    return ~((np.asarray(behaviour_a) == HOLD) & (np.asarray(behaviour_b) == HOLD))
