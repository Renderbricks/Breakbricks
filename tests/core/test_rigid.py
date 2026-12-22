"""Parts that are one chunk to the end of a run are one rigid body: repair and smoothing move them as one."""
import numpy as np
from bbcore import flicker as F
from bbcore import poses as P
from bbcore.repair import rigid_groups

ARMS = (5.0, 60.0)
BOX = np.array([[x, y, z] for x in (-4.0, 4) for y in (-4.0, 4) for z in (-4.0, 4)])
RADIUS = np.array([10.0, 10.0])


def swinging(frames=60, shake=0.0, kind=float):
    """Two parts of one chunk, 5 and 60 mm from the point it swings about by 1.2 rad, slower and slower, until it
    rests. shake: rad by which it nods to and fro in the frames 33 to 40, about another axis"""
    t = np.arange(frames)
    turn = 1.2 * (1 - np.exp(-t / 8.0))
    q = np.stack([np.cos(turn / 2), 0 * turn, 0 * turn, np.sin(turn / 2)], 1)
    nod = shake * np.where((t >= 33) & (t < 41), (-1.0) ** t, 0.0)
    q = P.multiply(q, np.stack([np.cos(nod / 2), 0 * nod, np.sin(nod / 2), 0 * nod], 1))
    p = np.zeros((frames, len(ARMS), 7))
    for i, arm in enumerate(ARMS):
        p[:, i, :3] = P.rotate(q, np.array([[arm, 0, 0]])) + [100.0, 50, 20]
        p[:, i, 3:] = q
    p[-8:] = p[-8]
    return p.astype(kind)


def chunk_record(p, labels=None, fixed=()):
    """All parts in one chunk (or as labels say) through the whole run, all moving, boxes of 8 mm"""
    frames, n = p.shape[:2]
    out = F.Record(np.tile(np.zeros(n, int) if labels is None else labels, (frames, 1)), np.ones((frames, n), bool),
                   np.tile(BOX, (n, 1, 1)), np.zeros(n, bool))
    out.fixed[list(fixed)] = True
    return out


def drift(p, a=0, b=1):
    """How far part b moves in the frame of part a over the run: the largest change of a number of its pose there"""
    rel = P.relative(p[:, a].astype(float), p[:, b].astype(float))
    return float(np.abs(rel - rel[0]).max())


def test_the_second_pass_smooths_a_group_as_one_body():
    """As a repair may leave it: two parts of a group nod together, the other parts of their chunk do not. The far
    part flickers, the near one hardly"""
    p = swinging(shake=0.002)
    still = swinging()[:, :1] + [0, 0, 30.0, 0, 0, 0, 0]
    p = np.concatenate([p, still, still, still], 1)
    record = chunk_record(p)
    assert (F.trembles(p, record.corners).max(0) > F.SMOOTH_MM).tolist() == [False, True, False, False, False]
    out = F.smooth(p, record, groups=np.array([1, 1, 2, 3, 4]))
    assert F.trembles(out, record.corners).max() <= F.SMOOTH_MM and drift(out) < 1e-9
    assert drift(F.smooth(p, record)) > 1e-4                    # alone, the far part leaves the near one


def loose():
    """Four parts: two with one label that do not move as one body, and a rigid pair one of which is led by hand"""
    p = np.concatenate([swinging(), swinging()[:, ::-1]], 1)
    p[:, 1, 0] += np.linspace(0, 3, len(p))
    return p, chunk_record(p, labels=[0, 0, 1, 1], fixed=[3]), np.full(4, 10.0)


def test_rigid_groups():
    p = np.concatenate([swinging(), swinging()], 1)
    radius = np.array([10.0, 12.0, 10.0, 10.0])
    record = chunk_record(p, labels=[0, 0, 5, 5])
    assert rigid_groups(p, radius, record).tolist() == [1, 1, 2, 2]         # the widest leads, else the first
    record.dynamic[-1, 2:] = False
    assert rigid_groups(p, radius, record).tolist() == [1, 1, 2, 3]         # what stands at the end


def test_what_is_no_rigid_body_leads_itself():
    p, record, radius = loose()
    assert rigid_groups(p, radius, record).tolist() == [0, 1, 2, 3]
