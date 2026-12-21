import csv
import hashlib
import json
import os
import random

import local
import pytest
import vendor
from bbcore import points

TABLE = os.path.join(local.DATA, "points.json.gz")


@pytest.fixture(scope="module")
def table():
    return points.load(TABLE)


def test_connectors_are_hashable_as_the_editor_makes_them(table):
    for found in table.values():
        for p in found:
            kind, gender, shapes, group = p.connector
            assert kind == p.kind and gender == p.gender and isinstance(shapes, frozenset) and isinstance(group, str)
            assert all(isinstance(s, tuple) and len(s) == 2 for s in shapes)
            hash(p.connector)


def test_connector_survives_the_file():
    connector = ("SNAP_CYL", "M", frozenset({("R", 6.0), ("A", 4.0)}), "takes tube")
    assert points.decode(points.encode(connector)) == connector


def test_axes_are_unit_vectors(table):
    for found in table.values():
        for p in found:
            assert abs(sum(v * v for v in p.axis) - 1) < 1e-4


def test_table_covers_the_list(table):
    source = points.source(TABLE)
    with open(os.path.join(local.DATA, "parts.csv"), encoding="utf-8-sig", newline="") as handle:
        named = {row["ldraw"] for row in csv.DictReader(handle) if row["ldraw"]}
    assert named <= set(table) | set(source["without_points"]) and not set(table) & set(source["without_points"])
    assert len(table) == source["all_parts"] > 20000 and os.path.getsize(TABLE) < 1.5e6
    assert source["licence"] == "CC BY-SA 4.0" and "Melkert" in source["from"] and len(source["shadow_commit"]) == 40


def test_the_measured_parts_keep_their_points(table):
    """What a Mecabricks model is connected by: the 2,639 parts of 0.3.0, recorded on 13774a6"""
    with open(os.path.join(local.DATA, "parts.csv"), encoding="utf-8-sig", newline="") as handle:
        named = sorted({row["ldraw"] for row in csv.DictReader(handle)} & set(table))
    found = hashlib.sha256()
    for name in named:
        found.update(json.dumps([name, [[*p.start, *p.axis, p.length, points.encode(p.connector)] for p in table[name]]])
                     .encode())
    assert (len(named), found.hexdigest()[:16]) == (2639, "e2d5bd3ce8faee30")


def test_only_the_named_parts_are_read(table):
    some = points.load(TABLE, ["3001.dat", "3023.dat", "no such part.dat"])
    assert set(some) == {"3001.dat", "3023.dat"} and all(some[name] == table[name] for name in some)
    assert len(some["3001.dat"]) == 22


@pytest.mark.models
def test_points_equal_the_live_library(table):
    import sys
    sys.path.insert(0, os.path.join(local.ROOT, "tools"))
    import build_points
    shadow, roots = local.libraries()
    library = vendor.load("ldraw_snap").Library(shadow, roots)
    fits = vendor.load("ldraw_snap").fits
    rng = random.Random(1)
    names = rng.sample(sorted(table), 20)
    live = {name: build_points.points_of(library, name) for name in names}
    for name in names:
        assert len(live[name]) == len(table[name])
        for a, b in zip(live[name], table[name], strict=True):
            assert a.connector == b.connector
            assert max(abs(x - y) for x, y in zip((*a.start, *a.axis, a.length), (*b.start, *b.axis, b.length), strict=True)) < 1e-4
    flat = [(a, b) for name in names for a, b in zip(live[name], table[name], strict=True)]
    for _ in range(200):
        (a, at), (b, bt) = rng.choice(flat), rng.choice(flat)
        assert fits(a.connector, b.connector) == fits(at.connector, bt.connector)
