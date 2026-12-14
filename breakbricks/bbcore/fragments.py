"""Into which pieces a model breaks: fragments of a wanted size along its connections.

A fragment that is hit leaves as a whole, so a model breaks into chunks and not into dust (units())."""
import heapq

import numpy as np

from .net import components

HOP_MM = 2.0                # added to the distance of two parts: many small steps are a longer way than one


def joined(n_parts, pairs, rows):
    """(n,) int32: one number for all parts that hang together by these rows of pairs"""
    return components(n_parts, np.asarray(pairs).reshape(-1, 2)[rows]).astype(np.int32)


def fragments(n_parts, pairs, centre, size, seed, whole):
    """(n,) int32: the fragment of every part, size parts on average. whole: (n,) groups that are never divided.
    The seeds lie as far from each other along the net as possible; every group belongs to the nearest one."""
    names, group = np.unique(whole, return_inverse=True)
    group = group.reshape(-1)
    count = len(names)
    if size <= 1:
        return group.astype(np.int32)
    weight = np.bincount(group, minlength=count)
    middle = np.stack([np.bincount(group, centre[:, k], count) for k in range(3)], 1) / weight[:, None]
    near = [{} for _ in range(count)]
    for a, b in group[np.asarray(pairs).reshape(-1, 2)].tolist():
        if a != b and b not in near[a]:
            near[a][b] = near[b][a] = float(np.linalg.norm(middle[a] - middle[b])) + HOP_MM
    distance, out = np.full(count, np.inf), np.full(count, -1, np.int32)
    wanted = min(count, max(1, round(n_parts / size)))
    node, number = int(np.random.default_rng(seed).integers(count)), 0
    while number < wanted or not np.isfinite(distance).all():
        distance[node], out[node] = 0.0, number
        heap = [(0.0, node)]
        while heap:
            way, i = heapq.heappop(heap)
            if way > distance[i]:
                continue
            for j, step in near[i].items():
                if way + step < distance[j]:
                    distance[j], out[j] = way + step, number
                    heapq.heappush(heap, (way + step, j))
        number += 1
        node = int(np.argmax(distance))             # unreached ones first: their distance is infinite
    return out[group]


def holding(unit, these):
    """(n,) bool: the unit of this part has one of these (n,) in it"""
    unit = np.asarray(unit)
    return np.isin(unit, unit[np.asarray(these, bool)])


def units(fragment, whole, anchored):
    """(n,) int32: what leaves together. A fragment, but one that holds an anchored part stands: of it only the group
    that is hit leaves"""
    fragment, whole = np.asarray(fragment, np.int64), np.asarray(whole, np.int64)
    stands = holding(fragment, anchored)
    key = np.where(stands, fragment.max(initial=0) + 1 + whole, fragment)
    return np.unique(key, return_inverse=True)[1].reshape(-1).astype(np.int32)
