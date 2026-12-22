"""Rapier behind the engine interface (engine.py), and two geometry questions it answers fast."""
import math
from dataclasses import dataclass, field

import numpy as np
import rapier3d as R

from . import nesting
from . import poses as P

_OBSTACLE = R.InteractionGroups(R.Group(1 << nesting.OBSTACLE), R.Group(nesting.ALL))
_PART = R.InteractionGroups(R.Group(1 << nesting.PLAIN), R.Group(nesting.ALL))
_NO_PART = 1 << 40          # user_data of what is no part: the engine's own 0 would be part 0 to the filter
_NOBODY = R.InteractionGroups(R.Group(0), R.Group(0))
_AT_HOME = np.array([0, 0, 0, 1.0, 0, 0, 0])
_STANDS, _MOVES, _LED = 0, 1, 2         # kinds of bodies that hold parts
_SCALE = 0.01               # geometry questions: mm -> engine units of 10 cm, where its tolerances are at home


def _hull(points):
    """(corners, triangles) of the convex hull; ValueError where the points have no volume. Rapier's hull gives up on
    some sets with corners that nearly coincide: then they are put together, step by step more of them"""
    points = np.asarray(points, float)
    middle = points.mean(0)
    for digits in (None, 4, 3, 2):
        some = points - middle if digits is None else np.unique(np.round(points - middle, digits), axis=0)
        try:
            corners, faces = R.SharedShape.convex_hull(some * _SCALE).as_convex_polyhedron().to_trimesh()
        except R.MeshConversionError:
            continue
        corners, faces = np.asarray(corners, float) / _SCALE + middle, np.asarray(faces, np.int64)
        if _volume(corners, faces) > 1e-9:
            return corners, faces
    raise ValueError("these points have no volume")


def _volume(corners, faces):
    a, b, c = (corners[faces[:, k]] - corners[0] for k in range(3))
    return abs((a * np.cross(b, c)).sum()) / 6


def hull(points):
    """Convex hull: its corner points and its planes (k, 4) with x . n + d <= 0 inside"""
    corners, faces = _hull(points)
    a, b, c = (corners[faces[:, k]] for k in range(3))
    normal = np.cross(b - a, c - a)
    size = np.linalg.norm(normal, axis=1)
    normal, a = normal[size > 1e-9] / size[size > 1e-9][:, None], a[size > 1e-9]
    normal *= np.where(((a - corners.mean(0)) * normal).sum(1) < 0, -1, 1)[:, None]
    return corners, np.concatenate([normal, -(a * normal).sum(1)[:, None]], 1)


def hull_triangles(points):
    """(t, 3, 3) the faces of the convex hull"""
    corners, faces = _hull(points)
    return corners[faces]


def decomposition(vertices, triangles):
    """[(k, 3) corners] convex pieces of a mesh; empty where the engine cannot take it apart"""
    try:
        shape = R.SharedShape.convex_decomposition(np.asarray(vertices, float) * _SCALE,
                                                   np.asarray(triangles, np.uint32)).as_compound()
        return [np.asarray(piece.as_convex_polyhedron().to_trimesh()[0], float) / _SCALE for _, piece in shape.shapes()]
    except (R.MeshConversionError, ValueError, AttributeError):
        return []


def volume(points):
    """Volume of the convex hull, mm3"""
    return _volume(*_hull(points))


def contacts(hulls, reach):
    """Pairs of hulls at most reach mm apart: (pairs (k, 2), depth of the overlap (k,), normal from the first to the
    second (k, 3))"""
    world = R.PhysicsWorld(gravity=(0, 0, 0))
    world.integration_parameters.length_unit = 0.3
    for i, points in enumerate(hulls):
        middle = points.mean(0)
        world.add_body(R.RigidBody.dynamic().translation(tuple(middle * _SCALE)),
                       [R.Collider.convex_hull((_hull(points)[0] - middle) * _SCALE).user_data(i)])
    world.detect_collisions()
    pairs, depth, normal = [], [], []
    for pair in world.narrow_phase.contact_pairs():
        best = None
        for manifold in pair.manifolds:
            for point in manifold.points:
                if best is None or point.dist < best[0]:
                    best = point.dist, manifold.data.normal
        if best is None or best[0] / _SCALE > reach:
            continue
        i, j = world.colliders[pair.collider1].user_data, world.colliders[pair.collider2].user_data
        n = np.array([best[1].x, best[1].y, best[1].z])
        pairs.append((i, j) if i < j else (j, i))
        normal.append(n if i < j else -n)
        depth.append(-best[0] / _SCALE)
    if not pairs:
        return np.empty((0, 2), np.int64), np.empty(0), np.empty((0, 3))
    order = np.lexsort(np.array(pairs).T[::-1])
    return np.array(pairs, np.int64)[order], np.array(depth)[order], np.array(normal)[order]


class _Partners:
    """The engine asks it about every pair of colliders one of which carries the flag for it (_skin): two parts that
    still sit in each other do not meet, all others do. Once per pair and step, so it does as little as it can"""

    def __init__(self, inside):
        self._inside, self._meet, self._part = inside, R.SolverFlags.COMPUTE_IMPULSES, {}

    def filter_contact_pair(self, ctx):
        part, one, two = self._part, ctx.collider1, ctx.collider2
        a, b = part.get(one), part.get(two)
        if a is None:
            a = part[one] = ctx.colliders[one].user_data
        if b is None:
            b = part[two] = ctx.colliders[two].user_data
        return None if (a, b) in self._inside else self._meet


@dataclass
class _Pusher:
    """A control object: it meets everything and takes nothing back"""
    handle: object              # of its collider
    strength: float             # times the weight of what it pushes
    now: np.ndarray             # its pose, and the one at the end of the next step
    next: np.ndarray
    stuck: dict = field(default_factory=dict)       # body -> (steps it has not followed, speed it lacked)

    def velocity(self, was, dt):
        """mm/s of its origin, rad/s, on its way from the pose was in the next step"""
        turn = P.multiply(self.next[3:], P.conjugate(was[3:]))
        return (self.next[:3] - was[:3]) / dt, P.rotation_vector(turn) / dt


class RapierEngine:
    """Implements engine.Engine. Inside, lengths are metres times settings.scale.

    Parts that stand still get a body each: a break then only takes out the parts that leave."""

    def __init__(self, settings, gravity, dt, friction):
        self.s, self.friction = settings, float(friction)
        self.k = settings.scale / 1000
        self._weight = float(np.linalg.norm(gravity)) * self.k         # what strength is counted in
        self._up = -np.asarray(gravity, float) / max(float(np.linalg.norm(gravity)), 1e-12)
        self.world = R.PhysicsWorld(gravity=tuple(np.asarray(gravity, float) * self.k))
        self.world.event_error_policy = "defer"     # an error in _Partners is raised by the step it happened in
        p = self.world.integration_parameters
        p.dt, p.num_solver_iterations, p.length_unit = dt, settings.solver_iterations, settings.length_unit
        p.contact_recycling = settings.contact_recycling
        p.contact_softness = R.SpringCoefficients(*settings.contact_softness)
        p.static_contact_softness = R.SpringCoefficients(*settings.static_contact_softness)
        p.normalized_max_corrective_velocity = settings.max_corrective_velocity
        self._shapes, self._mass, self._pose = {}, {}, np.empty((0, 7))     # shapes: [(piece, share of the mass)]
        self._corners, self._planes, self._studs, self._radius, self._led_parts = {}, {}, {}, {}, set()
        self._nest, self._home = None, {}
        self._stud = self._collider(("HULL", nesting.STUD_HULL), "a stud").build().shape
        self._bodies = {}                           # number -> (handle, parts, kind, local poses)
        self._owner = {}                            # part -> number
        self._next = 0
        self._led = {}                              # key -> handle
        self._moved = []                            # handles of what is led on in the next step
        self._pushers = {}                          # key -> Pusher
        self._spin = {}                             # handle of a moving body -> squared radius of its inertia
        self._force = None                          # what pressed() found last
        self._ear = None                            # collects the knocks; None: nobody listens
        self._seats = {}                            # collider -> (its part, its own pose in the part; None: the same)
        self._chunked = []                          # per part: it moves together with others
        self._before = {}                           # handle of a body awake -> its motion before the last step; a led
        # body that moves: None
        self._wide = {}                             # handle of a moving body -> its farthest corner from its middle
        self._past, self._braked = [], set()        # the last frames (poses, owners); numbers of bodies that rock
        self._gather()

    # -- shapes and poses -----------------------------------------------------------------------------------------
    def _collider(self, shape, name):
        kind, data = shape
        try:
            if kind == "HULL":
                made = R.Collider.convex_hull(_hull(data)[0] * self.k)
            elif kind == "BOX":
                made = R.Collider.cuboid(*(np.asarray(data, float) * self.k).tolist())
            elif kind == "BALL":
                made = R.Collider.ball(float(np.asarray(data).reshape(-1)[0]) * self.k)
            elif kind == "MESH":
                made = R.Collider.trimesh(np.asarray(data[0], float) * self.k, np.asarray(data[1], np.int64),
                                          R.TriMeshFlags.FIX_INTERNAL_EDGES)
            else:
                raise ValueError(f"unknown shape {kind}")
        except (R.MeshConversionError, ValueError) as error:
            raise ValueError(f"{name} has no usable collision shape ({error})") from error
        return made.friction(self.friction).restitution(self.s.restitution)

    def _place(self, pose):
        x, y, z = (pose[:3] * self.k).tolist()
        return R.Isometry3(R.Vec3(x, y, z), R.Rotation3(*pose[3:].tolist()))

    # -- engine.Engine --------------------------------------------------------------------------------------------
    def add_part(self, part, pieces, studs, mass, pose, led=False):
        if part >= len(self._pose):
            self._pose = np.concatenate([self._pose, np.full((part + 1 - len(self._pose), 7), np.nan)])
        pieces = [np.asarray(piece, float) for piece in pieces]
        if not pieces or any(len(p) < 4 or np.ptp(p, axis=0).min() < 1e-6 for p in pieces):
            raise ValueError(f"part {part} has no usable collision shape (flat or empty)")
        made = [self._collider(("HULL", piece), f"part {part}").build() for piece in pieces]
        size = np.array([m.volume for m in made])
        self._shapes[part] = [(m.shape, share) for m, share in zip(made, size / size.sum(), strict=True)]
        self._corners[part], self._planes[part] = pieces, [hull(piece)[1] for piece in pieces]
        self._studs[part] = np.asarray(studs, float).reshape(-1, 6)
        self._radius[part] = max(np.linalg.norm(piece, axis=1).max() for piece in pieces)
        self._mass[part], self._pose[part] = float(mass), pose
        if led:
            self._led_parts.add(part)

    def nest(self, nested, colour, cover, whole):
        n = len(self._pose)
        self._nest = nesting.Nest(*([some.get(i, ()) for i in range(n)] for some in (
            self._corners, self._planes, self._studs)), nested, colour, cover, whole)
        self._nest.look(self._pose)                 # a run may start with parts elsewhere
        self.world.physics_hooks = _Partners(self._nest.inside)
        self._asked = np.zeros(n, bool)             # per part: its colliders carry the flag for the filter

    def add_collider(self, key, shape, pose, moving, strength=0.0):
        if strength > 0 and shape[0] == "MESH":
            raise ValueError(f"collider {key} is a mesh and cannot push with limited strength")
        kind = R.RigidBody.kinematic_position_based() if moving or strength > 0 else R.RigidBody.fixed()
        made = self._collider(shape, f"collider {key}").collision_groups(_OBSTACLE).user_data(_NO_PART)
        if strength > 0:
            made = made.solver_groups(_NOBODY)      # its contacts are found, but do nothing
        pose = np.asarray(pose, float)
        self._led[key] = self.world.add_body(kind.position(self._place(pose)), [made])
        if strength > 0:
            handle, = self.world.rigid_bodies[self._led[key]].colliders
            self._pushers[key] = _Pusher(handle, float(strength), pose, pose)

    def move_collider(self, key, pose):
        self.world.rigid_bodies[self._led[key]].set_next_kinematic_position(self._place(pose))
        self._moved.append(self._led[key])
        if key in self._pushers:
            self._pushers[key].next = pose

    def move_part(self, part, pose):
        handle = self._bodies[self._owner[part]][0]
        self.world.rigid_bodies[handle].set_next_kinematic_position(self._place(pose))
        self._moved.append(handle)
        self._pose[part] = pose

    def listen(self, quiet):
        self._ear, self._quiet = R.ChannelEventCollector(), quiet * 1000 * self.s.scale
        self.world.event_handler = self._ear
        self.world.integration_parameters.contact_clustering = False    # on meshes it keeps the impulses to itself

    def regroup(self, labels, dynamic, touched=None):
        if self._nest is None:
            self.nest(np.empty((0, 2)), np.full(len(self._pose), -1), np.empty((0, 3)), self._pose)
        self._read()
        wanted = {}
        for part in sorted(self._mass):
            # standing and led parts: a body each
            kind = _LED if part in self._led_parts else _MOVES if dynamic[part] else _STANDS
            wanted.setdefault((kind, int(labels[part]) if kind == _MOVES else part), []).append(part)
        self._home = {part: key for key, parts in wanted.items() for part in parts}     # (kind, chunk or part)
        old, kept = self._bodies, set()
        self._bodies, motion = {}, {}
        for (kind, _), parts in wanted.items():
            was = self._owner.get(parts[0])
            if was is not None and old[was][1] == parts and old[was][2] == kind:
                self._bodies[was] = old[was]
                kept.add(was)
                continue
            moved = was is not None and old[was][2] == _MOVES
            if kind == _MOVES and moved and was not in motion:
                motion[was] = self._motion(old[was][0])
            flies = moved and touched is not None and not touched[parts].any()
            self._add(parts, kind, self._earlier(old[was][0]) if flies else motion.get(was) if moved else None)
        for number in old.keys() - kept:
            if self._ear is not None:
                for handle in self.world.rigid_bodies[old[number][0]].colliders:
                    self._seats.pop(handle, None)
            self.world.remove_body(old[number][0])
            self._spin.pop(old[number][0], None)
            self._wide.pop(old[number][0], None)
        self._owner = {part: number for number, body in self._bodies.items() for part in body[1]}
        self._force = None
        self._gather()

    def step(self):
        for pusher in self._pushers.values():
            self._push(pusher)
        if self._ear is not None:
            self._ear.clear()
            self._before, self._moved, bodies = dict.fromkeys(self._moved), [], self.world.rigid_bodies
            for handle in self._handles:
                body = bodies[handle]
                if not body.is_sleeping:
                    self._before[handle] = body.linvel, body.angvel, body.center_of_mass
        self.world.step()

    def part_poses(self):
        self._read()
        return self._pose.copy()

    def frame_done(self):
        pose = self.part_poses()
        free, changed = self._nest.look(pose)
        for part, stud in free:
            handle, parts, _, local = self._bodies[self._owner[part]]
            made = self.world.add_collider(self._stud_on(part, stud, local[parts.index(part)]), handle)
            if self._ear is not None:
                self._seats[made] = part, nesting.stud_pose(self._studs[part][stud])
        for part in changed:
            if self._asked[part] and not self._meets_a_partner(part):
                self._asked[part] = False
                for handle in self.world.rigid_bodies[self._bodies[self._owner[part]][0]].colliders:
                    collider = self.world.colliders[handle]
                    if collider.user_data == part:
                        collider.active_hooks = R.ActiveHooks.NONE
        for handle in self._handles:
            self._slow_down(self.world.rigid_bodies[handle])
        self._brake(pose)
        return pose

    def pressed(self, least):
        bodies = self.world.rigid_bodies
        if self._force is not None and all(bodies[handle].is_sleeping for handle in self._handles):
            return self._force                      # nothing has changed since
        standing = {body[0]: body[1][0] for body in self._bodies.values() if body[2] == _STANDS}
        colliders, out = self.world.colliders, np.zeros(len(self._pose))
        newton = 1 / (self.world.integration_parameters.dt * 1000 * self.s.scale)       # impulse in g m -> N
        for pair in self.world.narrow_phase.contact_pairs():
            force = pair.total_impulse_magnitude() * newton
            if force >= least and force > 0:
                for handle in (pair.collider1, pair.collider2):
                    part = standing.get(colliders[handle].parent)
                    if part is not None:
                        out[part] += force
        self._force = out
        return out

    def knocks(self):
        out, seats, chunked, pair_of = [], self._seats, self._chunked, self.world.narrow_phase.contact_pair
        colliders = self.world.colliders
        newton = 1 / (1000 * self.s.scale)
        for event in self._ear.drain_contact_force_events():
            one, two = event.collider1, event.collider2
            a, b = seats.get(one), seats.get(two)           # None: an obstacle
            hit_a, hit_b = a is not None and chunked[a[0]], b is not None and chunked[b[0]]
            if hit_a or hit_b:
                force, pair = event.total_force_magnitude * newton, pair_of(one, two)
                first = pair.collider1 == one
                speed = self._speed(colliders[one].parent) + self._speed(colliders[two].parent)
                if hit_a:
                    out.append((a[0], force, (pair, first, a[1], speed)))
                if hit_b:
                    out.append((b[0], force, (pair, not first, b[1], speed)))
        return out

    def _speed(self, handle):
        """mm/s: no point of the body was faster before the last step"""
        if handle not in self._before:
            return 0.0                              # it stood or slept
        if self._before[handle] is None:
            return math.inf                         # led: a press is slow and means it
        v, w, _ = self._before[handle]
        return math.hypot(v.x, v.y, v.z) / self.k + math.hypot(w.x, w.y, w.z) * self._wide[handle]

    def closing(self, knocks):
        return max((knock[2][3] for knock in knocks), default=0.0)

    def loads(self, knocks):
        rows, seats = [], []                                # per point: number of the knock, normal, impulse, place
        for number, (_, _, (pair, first, seat, _)) in enumerate(knocks):
            seats.append(_AT_HOME if seat is None else seat)
            for manifold in pair.manifolds:
                n = manifold.local_n1 if first else manifold.local_n2
                points = manifold.points                    # at most four are solved, others keep an old impulse
                for point in (points[solved.contact_id] for solved in manifold.data.solver_contacts):
                    if point.impulse > 0:
                        at = point.local_p1 if first else point.local_p2
                        rows.append((number, n.x, n.y, n.z, point.impulse, at.x, at.y, at.z))
        rows = np.array(rows, float).reshape(-1, 8)
        of, seats = rows[:, 0].astype(np.int64), np.array(seats, float).reshape(-1, 7)
        turn = seats[of, 3:]
        newton = 1 / (self.world.integration_parameters.dt * 1000 * self.s.scale)
        force = P.rotate(turn, -rows[:, 1:4] * rows[:, 4:5] * newton)       # the normal leads out of the part
        torque = np.cross(P.rotate(turn, rows[:, 5:] / self.k) + seats[of, :3], force)
        return tuple(np.stack([np.bincount(of, v[:, c], len(knocks)) for c in range(3)], 1) for v in (force, torque))

    # -- pushing and calming --------------------------------------------------------------------------------------
    def _push(self, pusher):
        """One impulse on every moving body the pusher is in, in the middle of the deepest contact: what takes it out
        of the way, but never more than its strength. A contact of the engine would be endlessly strong and crush what
        is in the way into its neighbours."""
        dt, k = self.world.integration_parameters.dt, self.k
        bodies, colliders, deepest = self.world.rigid_bodies, self.world.colliders, {}
        for pair in self.world.narrow_phase.contact_pairs_with(pusher.handle):
            first = pair.collider1 == pusher.handle
            try:
                other = colliders[pair.collider2 if first else pair.collider1]
            except R.InvalidHandle:                 # went with the last break
                continue
            body = other.parent
            if body not in self._spin:
                continue
            for manifold in pair.manifolds:
                inside = [point for point in manifold.points if point.dist < 0]
                dist = min((point.dist for point in inside), default=0.0)
                if dist < (deepest[body][0] if body in deepest else 0.0):
                    at = sum(_array(point.local_p2 if first else point.local_p1) * point.dist for point in inside)
                    at = other.position.transform_point(R.Point3(*(at / sum(point.dist for point in inside)).tolist()))
                    deepest[body] = dist, at, _array(manifold.data.normal) * (1 if first else -1)
        was, pusher.now = pusher.now, pusher.next
        before, pusher.stuck = pusher.stuck, {}
        if not deepest:
            return
        linear, spin = pusher.velocity(was, dt)
        rests = not (linear.any() or spin.any())
        most = self.s.push_speed * k
        for handle, (dist, at, normal) in deepest.items():
            body = bodies[handle]
            if rests and body.is_sleeping:
                continue
            place = _array(at)
            away = linear * k + np.cross(spin, place - was[:3] * k) - _array(body.velocity_at_point(at))
            out = min(-dist * self.s.push_rate / dt, most)
            speed = away @ normal + out
            if speed <= 0:
                continue
            steps, lacked = before.get(handle, (0, np.inf))     # it was told to go: did it?
            steps = steps + 1 if speed > lacked / 2 else max(0, steps - 1)
            pusher.stuck[handle] = steps, speed
            if steps > self.s.jammed_steps:
                normal = self._out_of_the_way(normal)
                speed = away @ normal + out
                if speed <= 0:
                    continue
            arm = np.cross(place - _array(body.center_of_mass), normal)
            mass = body.mass / (1 + arm @ arm / self._spin[handle])
            limit = body.mass * pusher.strength * self._weight * dt
            body.apply_impulse_at_point(tuple(normal * min(mass * speed, limit)), at, True)
            self._slow_down(body)

    def _slow_down(self, body):
        """Small parts that are knocked turn by half a turn per frame and more: that looks like flicker"""
        turns = _array(body.angvel)
        if turns @ turns > self.s.whirl ** 2:
            body.angvel = tuple(turns * (self.s.whirl / np.linalg.norm(turns)))

    def _out_of_the_way(self, normal):
        """Where to push what does not follow: pressed down onto something that stands it goes nowhere, so it is
        pushed level and a little up. Straight from above there is no such way"""
        down = min(0.0, normal @ self._up)
        level = normal - down * self._up
        length = np.linalg.norm(level)
        if down == 0 or length < 0.2:
            return normal
        way = level / length + self.s.jammed_up * self._up
        return way / np.linalg.norm(way)

    def _brake(self, pose):
        """Bodies that go to and fro on something without getting anywhere are damped until they get somewhere"""
        frames, more = self.s.brake
        owner = np.full(len(pose), -1)
        owner[list(self._owner)] = list(self._owner.values())
        self._past = [*self._past, (pose, owner)][-frames - 1:]
        if len(self._past) < 4:
            return
        radius = np.array([self._radius.get(p, 0.0) for p in range(len(pose))])

        def way(a, b):
            return np.linalg.norm(a[:, :3] - b[:, :3], axis=1) + radius * P.angle(a[:, 3:], b[:, 3:])
        path = sum(way(a, b) for (a, _), (b, _) in zip(self._past[:-1], self._past[1:], strict=True))
        slow = (way(self._past[0][0], pose) < 0.5 * path) & np.all([was == owner for _, was in self._past], axis=0)
        rock = {number for number, body in self._bodies.items() if body[2] == _MOVES and slow[body[1]].all()
                and (number in self._braked or self._touches(body[0]))}
        for number in sorted(rock ^ (self._braked & self._bodies.keys())):
            body = self.world.rigid_bodies[self._bodies[number][0]]
            extra = more if number in rock else 0.0
            body.linear_damping, body.angular_damping = self.s.linear_damping + extra, self.s.angular_damping + extra
        self._braked = rock

    def _touches(self, handle):
        """Whether a body lies on or against something. In the air, at the top of a throw, nothing may hold it"""
        pairs = self.world.narrow_phase
        return any(pair.has_any_active_contact for collider in self.world.rigid_bodies[handle].colliders
                   for pair in pairs.contact_pairs_with(collider))

    # -- bodies ---------------------------------------------------------------------------------------------------
    def _add(self, parts, kind, motion):
        self._asked[parts] = [self._meets_a_partner(part) for part in parts]
        pose = self._pose[parts]
        mass = np.array([self._mass[p] for p in parts])
        origin = np.array([0, 0, 0, 1.0, 0, 0, 0])
        if kind == _LED:
            origin = pose[0]
            body = R.RigidBody.kinematic_position_based()
        else:
            origin[:3] = (pose[:, :3] * mass[:, None]).sum(0) / mass.sum()
            body = R.RigidBody.dynamic() if kind == _MOVES else R.RigidBody.fixed()
        if kind == _MOVES:
            body = body.linear_damping(self.s.linear_damping).angular_damping(self.s.angular_damping).can_sleep(
                self.s.can_sleep)
        local = P.relative(origin[None], pose)
        colliders, seats = [], []
        for p, at in zip(parts, local, strict=True):
            place = self._place(at)
            colliders += [self._skin(R.Collider.new(shape).position(place).mass(self._mass[p] * share), p)
                          for shape, share in self._shapes[p]]
            bare = np.flatnonzero(self._nest.covered[p] == 0).tolist()
            colliders += [self._stud_on(p, stud, at) for stud in bare]
            if self._ear is not None:
                seats += [(p, None)] * len(self._shapes[p]) + [(p, nesting.stud_pose(self._studs[p][s])) for s in bare]
        handle = self.world.add_body(body.position(self._place(origin)), colliders)
        if self._ear is not None:
            self._seats.update(zip(self.world.rigid_bodies[handle].colliders, seats, strict=True))
        if motion is not None and kind == _MOVES:
            linear, spin, centre = motion
            body = self.world.rigid_bodies[handle]
            body.recompute_mass_properties_from_colliders(self.world.colliders)
            own = _array(body.center_of_mass)
            body.linvel, body.angvel = tuple(P.inherit(linear, spin, centre, own[None])[0]), tuple(spin)
        if kind == _MOVES:
            corners = np.concatenate([P.rotate(at[None, 3:], piece) + at[:3] for p, at in zip(parts, local, strict=True)
                                      for piece in self._corners[p]]) * self.k
            self._spin[handle] = max(float((corners ** 2).sum(1).mean()) / 2, 1e-12)
            self._wide[handle] = float(np.sqrt((corners ** 2).sum(1).max())) / self.k
        self._bodies[self._next] = handle, parts, kind, local
        self._next += 1

    def _stud_on(self, part, stud, at):
        """The collider of a stud on a part that stands at this pose in its body"""
        place = P.compose(at, nesting.stud_pose(self._studs[part][stud]))
        return self._skin(R.Collider.new(self._stud).position(self._place(place)).density(0.0), part)

    def _meets_a_partner(self, part):
        """Whether a part still sits in a partner it could meet: one in another body, one of the two moving. Only then
        the filter has to be asked about it. Rapier asks where either collider of a pair carries the flag, and what
        newly can meet has a new body on one side at least: so the colliders of bodies that stay need no visit"""
        home = self._home[part]
        return any(self._home[other] != home and _MOVES in (home[0], self._home[other][0])
                   for other in self._nest.partners[part])

    def _skin(self, collider, part):
        if self._ear is not None:
            collider = collider.active_events(R.ActiveEvents.CONTACT_FORCE_EVENTS).contact_force_event_threshold(
                self._quiet)
        if self._asked[part]:
            collider = collider.active_hooks(R.ActiveHooks.FILTER_CONTACT_PAIRS)
        return collider.friction(self.friction).restitution(self.s.restitution).collision_groups(_PART).user_data(part)

    def _motion(self, handle):
        body = self.world.rigid_bodies[handle]
        return _array(body.linvel), _array(body.angvel), _array(body.center_of_mass)

    def _earlier(self, handle):
        """The motion before the last step; what is not noted slept"""
        if handle in self._before:
            return tuple(_array(v) for v in self._before[handle])
        return np.zeros(3), np.zeros(3), _array(self.world.rigid_bodies[handle].center_of_mass)

    def _gather(self):
        """The moving bodies as flat arrays, so that reading the poses costs one call per body, not per part"""
        moving = [body for body in self._bodies.values() if body[2] == _MOVES]
        self._handles = [body[0] for body in moving]
        self._who = np.array([p for body in moving for p in body[1]], np.int64)
        self._of = np.repeat(np.arange(len(moving)), [len(body[1]) for body in moving]) if moving else self._who
        self._local = np.concatenate([body[3] for body in moving]) if moving else np.empty((0, 7))
        many = np.zeros(len(self._pose), bool)
        for body in moving:
            many[body[1]] = len(body[1]) > 1
        self._chunked = many.tolist()

    def _read(self):
        if self._handles:
            parent = np.empty((len(self._handles), 7))
            for row, handle in enumerate(self._handles):
                body = self.world.rigid_bodies[handle]
                t, q = body.translation, body.rotation
                parent[row] = t.x, t.y, t.z, q.w, q.i, q.j, q.k
            parent[:, :3] /= self.k
            parent[:, 3:] = P.unit(parent[:, 3:])
            self._pose[self._who] = P.compose(parent[self._of], self._local)

    # -- for tests ------------------------------------------------------------------------------------------------
    def asked(self, part):
        """Whether the filter is asked about the colliders of this part: all of them, or none"""
        colliders = self.world.colliders
        flags = {colliders[handle].active_hooks.contains(R.ActiveHooks.FILTER_CONTACT_PAIRS)
                 for handle in self.world.rigid_bodies[self._bodies[self._owner[part]][0]].colliders
                 if colliders[handle].user_data == part}
        assert len(flags) == 1
        return flags.pop()

    def asleep(self, part):
        return self.world.rigid_bodies[self._bodies[self._owner[part]][0]].is_sleeping

    def wake(self, part):
        self.world.rigid_bodies[self._bodies[self._owner[part]][0]].wake_up(True)

    def body_of(self, part):
        return self._owner[part]

    def braked(self, part):
        return self._owner[part] in self._braked

    def damping(self, part):
        body = self.world.rigid_bodies[self._bodies[self._owner[part]][0]]
        return body.linear_damping, body.angular_damping

    def set_velocity(self, part, linvel, angvel):
        """Of the body that holds this part: mm/s at its centre of mass, rad/s"""
        body = self.world.rigid_bodies[self._bodies[self._owner[part]][0]]
        body.linvel, body.angvel = tuple(np.asarray(linvel, float) * self.k), tuple(np.asarray(angvel, float))

    def velocity(self, part):
        """mm/s at the part's own origin, rad/s"""
        linear, spin, centre = self._motion(self._bodies[self._owner[part]][0])
        at = self.part_poses()[part, :3] * self.k
        return P.inherit(linear, spin, centre, at[None])[0] / self.k, spin


def _array(v):
    return np.array([v.x, v.y, v.z], float)
