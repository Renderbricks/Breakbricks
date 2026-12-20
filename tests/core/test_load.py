import os
import time

import local
import numpy as np
import pytest
import vendor
from bbcore import load as L
from bbcore import points
from bbcore.constants import KIND

STUD, PIN, AXLE, OTHER = (KIND.index(k) for k in ("stud", "pin/bar", "axle", "other"))
UP = np.array([[0.0, 0, 1]])


def chain(counts=(1, 4)):
    """Parts 10 mm apart along x, a row half way between two neighbours"""
    n = len(counts) + 1
    centre = np.stack([np.arange(n) * 10.0, np.zeros(n), np.zeros(n)], 1)
    pairs = np.stack([np.arange(n - 1), np.arange(1, n)], 1)
    return L.Solver(centre, pairs, centre[:-1] + [5.0, 0, 0], np.array(counts, float))


def test_two_rows_in_line_carry_the_whole_pull():
    load = np.zeros((3, 6))
    load[0, 0], load[2, 0] = -2, 2
    force, moment = chain().solve(load)
    assert np.allclose(force, [[2, 0, 0]] * 2, atol=1e-5) and np.allclose(moment, 0, atol=1e-5)


def test_bending_asks_both_rows_for_a_moment():
    load = np.zeros((3, 6))
    load[:, 2] = 1, -2, 1
    force, moment = chain().solve(load)
    assert np.allclose(force[:, 2], [-1, 1], atol=1e-5) and np.allclose(np.abs(moment[:, 1]), 5, atol=1e-4)


def random_net(rng, n):
    """A connected net with loops and a load in balance"""
    centre = rng.uniform(-50, 50, (n, 3))
    pairs = [(int(rng.integers(0, i)), i) for i in range(1, n)]
    pairs += [tuple(sorted(rng.choice(n, 2, False).tolist())) for _ in range(n // 2)]
    pairs = np.array(sorted(set(pairs)))
    at = centre[pairs].mean(1) + rng.uniform(-4, 4, (len(pairs), 3))
    count = rng.integers(1, 9, len(pairs)).astype(float)
    mass, spin2 = rng.uniform(1e-7, 1e-5, n), rng.uniform(5, 80, n)
    load = L.left_over(rng.normal(size=(n, 3)), rng.normal(size=(n, 3)) * 8, centre, mass, spin2)
    return centre, pairs, at, count, load


def dense(centre, pairs, at, count, load):
    """The same springs as one big system, solved by numpy"""
    n, K, rows = len(centre), np.zeros((6 * len(centre),) * 2), []
    for (a, b), where, k in zip(pairs, at, count, strict=True):
        J = np.zeros((6, 6 * n))
        for part, sign in ((a, -1), (b, 1)):
            x, y, z = where - centre[part]
            J[:3, 6 * part:6 * part + 3] += sign * np.eye(3)
            J[:3, 6 * part + 3:6 * part + 6] += -sign * np.array([[0, -z, y], [z, 0, -x], [-y, x, 0]])
            J[3:, 6 * part + 3:6 * part + 6] += sign * np.eye(3)
        S = np.diag([k] * 3 + [k * L.KR] * 3)
        K += J.T @ S @ J
        rows.append(S @ J)
    K[:6, :6] += np.eye(6) * np.trace(K)
    inner = np.array(rows) @ np.linalg.solve(K, load.reshape(-1))
    return inner[:, :3], inner[:, 3:]


@pytest.mark.parametrize("few", [60, 4])
def test_random_nets_against_one_big_system(few, monkeypatch):
    monkeypatch.setattr(L, "DENSE", few)
    rng = np.random.default_rng(5)
    for n in (3, 7, 12, 25, 40):
        centre, pairs, at, count, load = random_net(rng, n)
        force, moment = L.Solver(centre, pairs, at, count).solve(load)
        want_force, want_moment = dense(centre, pairs, at, count, load)
        assert np.abs(force - want_force).max() < 1e-8 * np.abs(want_force).max()
        assert np.abs(moment - want_moment).max() < 1e-8 * np.abs(want_moment).max()


def test_many_loads_at_once_are_the_single_ones():
    centre, pairs, at, count, load = random_net(np.random.default_rng(1), 20)
    solver = L.Solver(centre, pairs, at, count)
    force, moment = solver.solve(np.stack([load, -2 * load], 2))
    one_force, one_moment = solver.solve(load)
    assert np.allclose(force[..., 0], one_force) and np.allclose(force[..., 1], -2 * one_force)
    assert np.allclose(moment[..., 0], one_moment)


def test_left_over_is_in_balance_and_free_fall_asks_nothing():
    rng = np.random.default_rng(2)
    centre, mass, spin2 = rng.uniform(-50, 50, (9, 3)), rng.uniform(1e-6, 1e-5, 9), rng.uniform(5, 50, 9)
    left = L.left_over(rng.normal(size=(9, 3)), rng.normal(size=(9, 3)), centre, mass, spin2)
    middle = (centre * mass[:, None]).sum(0) / mass.sum()
    assert np.abs(left[:, :3].sum(0)).max() < 1e-9
    assert np.abs((left[:, 3:] + np.cross(centre - middle, left[:, :3])).sum(0)).max() < 1e-9
    falling = L.left_over(mass[:, None] * [[0, 0, -9810.0]], np.zeros((9, 3)), centre, mass, spin2)
    assert np.abs(falling).max() < 1e-12


def asks(kind, count, way=UP, force=(0, 0, 0), moment=(0, 0, 0)):
    return float(L.use(np.array([force], float), np.array([moment], float), np.asarray(way, float), np.array([kind]),
                       np.array([float(count)]))[0])


def test_studs_give_way_to_pull_and_prying_not_to_pressure():
    assert asks(STUD, 1, force=(0, 0, 2)) == pytest.approx(2)
    assert asks(STUD, 1, force=(0, 0, -2)) == 0
    assert asks(STUD, 1, force=(4, 0, 0)) == pytest.approx(1)
    assert asks(STUD, 1, moment=(8, 0, 0)) == pytest.approx(1)
    assert asks(STUD, 1, force=(0, 0, -0.5), moment=(8, 0, 0)) == pytest.approx(0.5)
    assert asks(STUD, 4, force=(0, 0, 2)) == pytest.approx(0.5)


def test_pins_slide_both_ways_and_the_rest_holds_any_way():
    assert asks(PIN, 1, force=(0, 0, 3)) == asks(AXLE, 1, force=(0, 0, -3)) == pytest.approx(1.5)
    assert asks(PIN, 1, force=(10, 0, 0)) == pytest.approx(0.5)
    assert asks(OTHER, 1, force=(0, 0, -2)) == pytest.approx(1)
    assert asks(STUD, 1, way=[[0, 0, 0]], force=(0, 0, -2)) == pytest.approx(1)


def test_the_slider_halves_the_hold_every_twenty_percent():
    assert [L.hold(s, 1.0) for s in (0.2, 0.4, 0.5, 0.6, 1.0)] == pytest.approx([4, 2, 1.41421, 1, 0.25], rel=1e-5)


def wall(masses=1.0, studs=1.0, n=12):
    """A row of bricks on studs, 8 mm apart"""
    centre = np.stack([np.zeros(n), np.zeros(n), np.arange(n) * 9.6], 1)
    pairs = np.stack([np.arange(n - 1), np.arange(1, n)], 1)
    return L.Joints(pairs, np.zeros(n - 1, np.uint8), np.full(n - 1, 4.0 * studs), centre[:-1] + [0, 0, 4.8],
                    np.tile([0, 0, 1.0], (n - 1, 1)), centre, np.full(n, 2.3e-6 * masses), np.full(n, 20.0),
                    np.full(n, 12.0))


def test_the_standard_knock_follows_mass_and_studs():
    knock = L.standards(wall())[0]
    assert knock > 0 and knock == L.standards(wall())[0]
    assert L.standards(wall(masses=2))[0] == pytest.approx(2 * knock)
    assert L.standards(wall(studs=2))[0] == pytest.approx(knock / 2, rel=0.35)  # prying grows slower


def test_the_standard_knock_of_loose_parts_is_nothing():
    w = wall(n=3)
    none = L.Joints(w.pairs[:0], w.kind[:0], w.count[:0], w.at[:0], w.way[:0], w.centre, w.mass, w.spin2, w.radius)
    assert L.standards(none)[0] == 0.0


def test_a_connection_holds_what_the_models_weight_asks():
    """A long row of parts lying on its end part: least is three times that, and grows with the mass"""
    row = wall()
    knock, least = L.standards(row)
    assert (least > 0).all() and least.max() < knock
    total, size = row.mass.sum(), np.ptp(row.centre[:, 2]) + 24
    ratio = L.CARRIES * L.GRAVITY * L.TAU / np.sqrt(2 * L.GRAVITY * size)
    assert least.max() >= ratio * knock and total > 0
    assert np.allclose(L.standards(wall(masses=2))[1], 2 * least)


def test_a_model_may_stand_on_each_of_its_feet():
    """A table: the top hangs on four legs. Upright, every leg holds three times the whole weight"""
    legs = np.array([[x, 0.0, y] for x in (-40.0, 40) for y in (-40.0, 40)])
    centre = np.concatenate([[[0, 20.0, 0]], legs])
    pairs = np.stack([np.zeros(4, int), np.arange(1, 5)], 1)
    table = L.Joints(pairs, np.full(4, OTHER, np.uint8), np.ones(4), legs + [0, 10.0, 0], np.zeros((4, 3)), centre,
                     np.array([1e-4, 1e-6, 1e-6, 1e-6, 1e-6]), np.full(5, 100.0), np.full(5, 12.0))
    low = np.array([15.0, -10, -10, -9.5, 0])                           # the last leg is too short: no foot
    _, without = L.standards(table)
    _, least = L.standards(table, low)
    weight = 1e-4 * L.GRAVITY
    assert (least[:3] >= 0.9 * 3 * weight / 2).all() and (least >= without).all()
    assert least[3] == pytest.approx(max(without[3], least[3])) and least[0] > without.min()


def test_every_group_of_a_model_carries_itself():
    """Two separate builds: the knock is that of the bigger one, the least of each its own"""
    big, small = wall(n=12), wall(n=5)
    both = L.Joints(np.concatenate([big.pairs, small.pairs + 12]), np.r_[big.kind, small.kind],
                    np.r_[big.count, small.count], np.r_[big.at, small.at + 500], np.r_[big.way, small.way],
                    np.r_[big.centre, small.centre + 500], np.r_[big.mass, small.mass], np.r_[big.spin2, small.spin2],
                    np.r_[big.radius, small.radius])
    knock, least = L.standards(both)
    assert knock == pytest.approx(L.standards(big)[0])
    assert np.allclose(least, np.r_[L.standards(big)[1], L.standards(small)[1]])


def test_reach_is_never_below_what_a_load_asks():
    """The bound for skipping: what a load asks is at most the sum of what its parts could ask"""
    rng = np.random.default_rng(8)
    n = 20
    centre, pairs, at, count, _load = random_net(rng, n)
    mass, spin2 = rng.uniform(1e-6, 1e-5, n), rng.uniform(5, 50, n)
    way = rng.normal(size=(len(pairs), 3))
    way /= np.linalg.norm(way, axis=1, keepdims=True)
    kind = rng.integers(0, 4, len(pairs))
    solver = L.Solver(centre, pairs, at, count)
    reach = L.reach(solver, centre, mass, spin2, way, kind, count)
    assert reach.shape == (n, 6)
    tightest = 0
    for _ in range(200):
        load = np.zeros((n, 6))
        some = rng.choice(n, int(rng.integers(1, 4)), False)
        load[some] = rng.normal(size=(len(some), 6)) * [1, 1, 1, 8, 8, 8]
        need = L.use(*solver.solve(L.left_over(load[:, :3], load[:, 3:], centre, mass, spin2)), way, kind, count).max()
        bound = (np.abs(load) * reach).sum()
        assert need <= bound * (1 + 1e-9)
        tightest = max(tightest, need / bound)
    assert tightest > 0.4                                               # and not a useless one


@pytest.mark.models
def test_a_real_model_is_solved_fast_and_its_standard_knock_is_the_measured_one():
    from bbcore import model, net
    galaxy = model.read(vendor.load("zmbx").read_scene(local.model("10497-Galaxy-Explorer.zmbx")),
                        vendor.load("mb_to_ldraw").read_list(local.DATA)[0],
                        points.load(os.path.join(local.DATA, "points.json.gz")))
    engine = pytest.importorskip("bbcore.engine_rapier")
    found = model.fasten_loose(galaxy, net.build(galaxy.scene, galaxy.parts, galaxy.table,
                                                 vendor.load("ldraw_snap").fits), engine)
    joints = L.joints_of(found, model.shapes_of(galaxy, engine))
    start = time.perf_counter()
    knock = L.standards(joints)[0]
    seconds = time.perf_counter() - start
    assert knock == pytest.approx(2.849, rel=0.01) and seconds < 1.0    # run 261220_impact_load
