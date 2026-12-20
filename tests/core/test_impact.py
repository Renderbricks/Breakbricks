"""From the knocks to what opens, with an engine that only hands over what the test wrote down."""
from dataclasses import replace

import numpy as np
import pytest
from bbcore import impact as I
from bbcore import load as L
from bbcore.bonds import Bonds as Live
from bbcore.bonds import Breaks
from bbcore.constants import KIND, NEVER

STUD, FASTENED = KIND.index("stud"), KIND.index("fastened")


class Told:
    """step: [(part, force, torque)] in the part's own frame; speed: mm/s at which everything met"""
    def __init__(self, speed=1000.0):
        self.step, self.speed = [], speed

    def knocks(self):
        return [(part, float(np.linalg.norm(force)), (force, torque)) for part, force, torque in self.step]

    def loads(self, knocks):
        told = [knock[2] for knock in knocks]
        return np.array([t[0] for t in told], float), np.array([t[1] for t in told], float)

    def closing(self, knocks):
        return self.speed


def line(counts=(1,), kind=STUD):
    """Parts on each other along z, 10 mm apart"""
    n = len(counts) + 1
    centre = np.stack([np.zeros(n), np.zeros(n), np.arange(n) * 10.0], 1)
    pairs = np.stack([np.arange(n - 1), np.arange(1, n)], 1)
    return L.Joints(pairs, np.full(n - 1, kind, np.uint8), np.array(counts, float), centre[:-1] + [0, 0, 5.0],
                    np.tile([0.0, 0, 1], (n - 1, 1)) * (kind == STUD), centre, np.full(n, 1e-6), np.full(n, 20.0),
                    np.full(n, 8.0))


def bonds_of(joints, firm=False, hold=1.0):
    n, m = len(joints.centre), len(joints.pairs)
    return Live(Breaks(joints.pairs.astype(np.int32), np.full(m, NEVER, np.int64), np.zeros(n, bool),
                       np.full(n, NEVER, np.int64), np.arange(n, dtype=np.int32), np.full(m, firm), np.zeros(n, bool),
                       impact_n=hold), 1)


def pull(force, n=2, torque=0.0):
    """The first and the last part are pulled apart"""
    return [(0, (0, 0, -force), (torque, 0, 0)), (n - 1, (0, 0, force), (-torque, 0, 0))]


def play(joints, steps, dt=0.001, firm=False, skip=True, hold=1.0, speed=1000.0):
    bonds, engine = bonds_of(joints, firm, hold), Told(speed)
    watch = I.Impact(joints, hold, dt, skip)
    labels, dynamic = bonds.groups(1)
    for k, told in enumerate(steps):
        alone = np.bincount(labels)[labels] < 2
        engine.step = [knock for knock in told if not alone[knock[0]]]
        if watch.look(engine, labels, dynamic, bonds, 10 + k) is not None:
            labels, dynamic = bonds.groups(10 + k)
    return bonds, watch


def test_a_knock_is_spread_over_four_milliseconds():
    assert not play(line(), [pull(3.9)])[0].open.any()
    bonds, _ = play(line(), [pull(4.1)])
    assert bonds.open.all() and bonds.opened_at.tolist() == [10] and bonds.on_impact.all()


def test_a_lasting_load_opens_when_the_window_is_full():
    assert play(line(), [pull(1.1)] * 3 + [pull(1.1)])[0].opened_at.tolist() == [13]
    assert not play(line(), [pull(0.9)] * 9)[0].open.any()


@pytest.mark.parametrize("dt", [0.013, 1 / 240, 1 / 360, 1 / 384, 0.002, 1 / 960, 0.001, 0.0005, 0.00025])
def test_quality_does_not_change_what_a_knock_breaks(dt):
    """The same impulse in shorter steps"""
    assert play(line(), [pull(0.0042 / dt)], dt)[0].open.all()
    assert not play(line(), [pull(0.0038 / dt)], dt)[0].open.any()


def test_pressure_closes_studs_and_opens_what_is_only_fastened():
    assert not play(line(), [pull(-400.0)])[0].open.any()
    assert play(line(kind=FASTENED), [pull(-400.0)])[0].open.all()


def test_a_firm_connection_never_opens():
    assert not play(line(), [pull(400.0)] * 5, firm=True)[0].open.any()


def test_a_connection_holds_its_least():
    """However soft the slider is: what the model's own weight asks never opens it"""
    joints = replace(line(), least=np.array([5.0]))
    assert not play(joints, [pull(4.0)] * 20)[0].open.any()
    assert play(joints, [pull(5.5)] * 20)[0].open.all()


def test_the_weakest_connection_opens():
    assert play(line((1, 4)), [pull(8.0, 3)])[0].open.tolist() == [True, False]


def test_a_break_takes_the_knock_with_it():
    """What is left does not break from the same knock a step later"""
    bonds, _ = play(line((1, 2)), [pull(8.0, 3), [(1, (0, 0, -0.1), (0, 0, 0)), (2, (0, 0, 0.1), (0, 0, 0))]])
    assert bonds.open.tolist() == [True, False]


def test_a_break_leaves_the_knocks_of_other_chunks():
    """Two chunks of two parts. The second is pulled over two steps, the first breaks in between"""
    four = line((1, 1, 1))
    rows = np.array([0, 2])
    joints = replace(four, pairs=four.pairs[rows], kind=four.kind[rows], count=four.count[rows], at=four.at[rows],
                     way=four.way[rows])
    half = [(2, (0, 0, -2.1), (0, 0, 0)), (3, (0, 0, 2.1), (0, 0, 0))]
    assert play(joints, [half, half])[0].opened_at.tolist() == [NEVER, 11]
    assert play(joints, [half + pull(8.0), half])[0].opened_at.tolist() == [10, 11]


def test_what_lies_still_carries_what_lies_on_it():
    """No knock, however heavy: it goes on carrying that, and some more, also when something taps it"""
    joints, engine = line(), Told(speed=0.0)
    bonds, watch = bonds_of(joints), I.Impact(joints, 1.0, 0.001)
    state = bonds.groups(1)
    engine.step = pull(6.0)
    for k in range(20):
        assert watch.look(engine, *state, bonds, k) is None
    engine.speed = 1000.0
    assert watch.look(engine, *state, bonds, 20) is None
    engine.step = pull(60.0)
    assert watch.look(engine, *state, bonds, 21) is not None and bonds.open.all()


def test_a_bound_of_exactly_the_hold_is_solved():
    """The bound is worked out in other steps than the load, so it may come out a hair too low"""
    joints, hair = line(), 1 + 2e-7
    quick, watch = play(joints, [pull(0.001)] * 20)
    net = watch.nets[0]
    net.far = {part: 0.5 / hair for part in net.far}
    net.last = None
    engine = Told()
    engine.step = pull(watch.window)
    watch.ring = []
    solved = watch.solved
    watch.look(engine, *quick.groups(1), quick, 30)
    assert watch.solved == solved + 1


def test_touched_names_the_parts_that_were_knocked():
    joints, engine = line((1, 4)), Told()
    bonds, watch = bonds_of(joints), I.Impact(joints, 1.0, 0.001)
    engine.step = pull(8.0, 3)
    assert watch.look(engine, *bonds.groups(1), bonds, 1).tolist() == [True, False, True]


def test_a_chunk_that_keeps_together_forgets_the_open_connection():
    """Two connections between the same parts: the second one carries alone once the first has opened"""
    two = line()
    joints = L.Joints(np.repeat(two.pairs, 2, 0), np.array([STUD, FASTENED], np.uint8), np.array([1.0, 8.0]),
                      np.repeat(two.at, 2, 0) + [[0, 30.0, 0], [0, -1.0, 0]], np.array([[0, 0, 1.0], [0, 0, 0]]),
                      two.centre, two.mass, two.spin2, two.radius)
    bonds, engine, watch = bonds_of(joints), Told(), I.Impact(joints, 1.0, 0.004)
    state = bonds.groups(1)
    engine.step = pull(0.1)
    assert watch.look(engine, *state, bonds, 1) is None and len(watch.nets[0].rows) == 2
    bonds.knocked(np.array([True, False]), 2)
    state = bonds.groups(2)
    assert watch.look(engine, *state, bonds, 2) is None and watch.nets[0].rows.tolist() == [1]


def test_skipping_changes_nothing():
    """What is left out could not have opened anything: random knocks on a net with loops"""
    rng = np.random.default_rng(4)
    n = 12
    centre = rng.uniform(-30, 30, (n, 3))
    pairs = np.array(sorted({tuple(sorted(p)) for p in [(i, int(rng.integers(0, i))) for i in range(1, n)]
                             + [tuple(rng.choice(n, 2, False).tolist()) for _ in range(8)]}))
    way = rng.normal(size=(len(pairs), 3))
    joints = L.Joints(pairs, rng.integers(0, 6, len(pairs)).astype(np.uint8), rng.integers(1, 9, len(pairs)) * 1.0,
                      centre[pairs].mean(1), way / np.linalg.norm(way, axis=1, keepdims=True), centre,
                      np.full(n, 2e-6), np.full(n, 20.0), np.full(n, 12.0))
    steps = []
    for _ in range(300):
        force = rng.normal(size=(2, 3)) * rng.choice([0.2, 1, 12], p=[0.6, 0.35, 0.05])
        arm = rng.normal(size=(2, 3))
        arm *= rng.uniform(0, 12, (2, 1)) / np.linalg.norm(arm, axis=1, keepdims=True)
        steps.append([(int(p), tuple(f), tuple(np.cross(a, f)))
                      for p, f, a in zip(rng.choice(n, 2, False), force, arm, strict=True)])
    quick, watch = play(joints, steps, hold=0.6)
    full, other = play(joints, steps, hold=0.6, skip=False)
    assert quick.opened_at.tolist() == full.opened_at.tolist() and 0 < quick.on_impact.sum() < len(pairs)
    assert watch.skipped > watch.solved > 0 and other.skipped == 0
