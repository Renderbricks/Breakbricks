"""What a part without a known connection is fastened to: the part whose surface it touches, never one it merely stands
inside of (user's test of 24.12.2026: a minifigure's visor hung on the canopy of its cockpit, 12 mm away)."""
import numpy as np
from bbcore import model, net

BOX = np.array([[x, y, z] for x in (0, 1) for y in (0, 1) for z in (0, 1)], float)
SIDES = np.array([[0, 1, 3], [0, 3, 2], [4, 7, 5], [4, 6, 7], [0, 5, 1], [0, 4, 5], [2, 3, 7], [2, 7, 6], [0, 2, 6],
                  [0, 6, 4], [1, 5, 7], [1, 7, 3]])


def solid(*boxes):
    """(vertices, triangles) of boxes, each (low, high)"""
    corners = [BOX * (np.subtract(high, low)) + low for low, high in boxes]
    return np.concatenate(corners), np.concatenate([SIDES + 8 * k for k in range(len(boxes))])


def standing(*meshes):
    """A Model of parts that stand where their meshes are"""
    n = len(meshes)
    return model.Model({}, {}, {}, [str(i) for i in range(n)], np.arange(n), [v for v, _ in meshes], list(meshes),
                       [np.empty((0, 6))] * n, np.repeat(np.eye(4)[None], n, 0), (), np.zeros(n, np.uint8))


def joined(n, *pairs):
    k = len(pairs)
    return net.Net(n, np.array(pairs, np.int32).reshape(-1, 2), np.zeros(k, np.uint8), np.ones(k, np.uint16),
                   np.zeros((k, 3), np.float32), np.zeros((k, 3), np.float32), np.zeros(n, np.uint8))


def fastened(parts, known):
    return sorted(model.fasten_loose(parts, known).pairs[len(known.pairs):].tolist())


# a cockpit 40 mm wide under a hollow canopy with walls of 1.5 mm; the head stands in the middle of it
FLOOR = solid(((0, -3, 0), (40, 0, 40)))
CANOPY = solid(((0, 0, 0), (1.5, 40, 40)), ((38.5, 0, 0), (40, 40, 40)), ((0, 0, 0), (40, 40, 1.5)),
               ((0, 0, 38.5), (40, 40, 40)), ((0, 38.5, 0), (40, 40, 40)))
HEAD = solid(((15, 0, 15), (25, 20, 25)))


def test_a_hat_hangs_on_the_head_and_not_on_the_canopy_around_it():
    hat = solid(((14, 20.05, 14), (26, 22, 26)))
    assert fastened(standing(CANOPY, FLOOR, HEAD, hat), joined(4, (0, 1), (1, 2))) == [[2, 3]]


def test_what_touches_nothing_hangs_on_the_nearest_surface():
    """3 mm above the head, 14 mm below the canopy"""
    hat = solid(((14, 23, 14), (26, 24.5, 26)))
    assert fastened(standing(CANOPY, FLOOR, HEAD, hat), joined(4, (0, 1), (1, 2))) == [[2, 3]]


def test_what_touches_the_canopy_still_hangs_on_it():
    lamp = solid(((18, 36, 18), (22, 38.45, 22)))
    assert fastened(standing(CANOPY, FLOOR, HEAD, lamp), joined(4, (0, 1), (1, 2))) == [[0, 3]]


def test_a_visor_hangs_on_the_helmet_and_the_helmet_on_the_head():
    """Two loose parts, one on the other, as in the user's model"""
    helmet, visor = solid(((14, 20, 14), (26, 24, 26))), solid(((14, 20, 26.02), (26, 24, 27)))
    assert fastened(standing(CANOPY, FLOOR, HEAD, helmet, visor), joined(5, (0, 1), (1, 2))) == [[2, 3], [3, 4]]


def test_a_part_far_away_is_fastened_all_the_same():
    far = solid(((200, 0, 0), (210, 5, 10)))
    assert len(fastened(standing(FLOOR, HEAD, far), joined(3, (0, 1)))) == 1


def test_a_bar_across_a_beam_hangs_on_the_beam():
    """It touches the beam with its middle, where it has no vertices; the post stands 1.5 mm from its end"""
    beam, bar = solid(((-4, 0, -40), (4, 8, 40))), solid(((-40, 8.05, -1.5), (40, 11, 1.5)))
    post = solid(((41.5, 0, -4), (49, 30, 4)))
    base = solid(((-60, -3, -60), (60, 0, 60)))
    assert fastened(standing(base, beam, post, bar), joined(4, (0, 1), (0, 2))) == [[1, 3]]


def test_two_models_side_by_side_are_not_measured_part_by_part(monkeypatch):
    """5 mm apart, 400 parts each: the first pair that is as near as its boxes settles it"""
    from bbcore import shapes
    walls = [[solid(((x, y, z), (x + 8, y + 9.6, z + 8))) for y in np.arange(20) * 9.6 for z in np.arange(20) * 8.0]
             for x in (0, 13)]
    measured, real = [], shapes.gap
    monkeypatch.setattr(shapes, "gap", lambda *args: measured.append(1) or real(*args))
    chain = [(k, k + 1) for k in range(799) if k != 399]
    (one, other), = fastened(standing(*walls[0], *walls[1]), joined(800, *chain))
    assert one < 400 <= other and len(measured) < 10


def test_the_gap_of_two_detailed_parts_is_found_quickly():
    """The nearest point of a mesh with many faces, against the slow way"""
    from bbcore import shapes
    way = np.random.default_rng(1).normal(size=(3000, 3))
    ball = way / np.linalg.norm(way, axis=1)[:, None] * 10
    faces = ball[np.random.default_rng(2).integers(0, 3000, (4000, 3))]
    other = ball + (27, 3, 1)
    slow = shapes.surface_distance(other[::1], faces, 30).min()
    assert shapes.nearest(other, faces, 30) == slow
    assert shapes.nearest(other, faces, slow / 2) == np.inf


def test_the_order_of_new_connections_does_not_depend_on_how_much_they_touch():
    """What touches most is chosen first, but written in the order of the search: another order, another run"""
    base = solid(((0, -3, 0), (100, 0, 40)))
    overhanging, flush = solid(((-10, 0, 10), (10, 5, 20))), solid(((80, 0, 10), (90, 5, 20)))
    parts = standing(base, overhanging, flush)
    assert model.fasten_loose(parts, joined(3)).pairs.tolist() == [[0, 1], [0, 2]]
