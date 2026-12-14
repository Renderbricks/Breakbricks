"""The snap points of LDraw parts, from the LDCad Shadow Library (CC BY-SA 4.0; Studio's connectivity is never
read - its licence forbids it).

    Library(shadow, roots)          a reader: the shadow library and the folders of the LDraw parts (overlay first)
    Library.points(name)            the points of a part file: [Point] in the part's own space, LDU, cached
    Library.part_points(name)       those of a part as the editor shows them: plus a point between every four studs
                                    and one in every tube underneath (tube_point), the single-stud mark (takes_tube)
    Library.tubes(name)             the tube points of a file, inherited like points but kept apart from them
    gaps(points)                    the points between four studs that form a square (made from the studs)
    parse(line)                     a "0 !LDCAD SNAP_..." line -> (kind, {parameter: text}) or None
    grid_offsets(text)              the offsets of a grid "C 4 C 2 20 20" (X / Z) or "1 C 2 1 0 46 0" (X / Y / Z)

The shadow library holds, for a file of the LDraw library, a file of the same name with meta lines only
(https://www.melkert.net/LDCad/tech/meta; notes in _CLAUDE_\\ldraw\\research\\ldcad_snap_meta.md):

    SNAP_CYL   a hole or peg along the shape's -Y: gender M / F, secs (round, axle, square sections), caps, grid
    SNAP_CLP   a clip (female), SNAP_FGR fingers, SNAP_GEN a generic shape, SNAP_SPH a ball
    SNAP_INCL  the own lines of another shadow file, placed by pos / ori, repeated by grid (not recursive)
    SNAP_CLEAR the inherited points of this file: all, or those of one id

A part's points: those it inherits through the type 1 lines of its LDraw file (a stud.dat placed eight times gives
eight studs; a subpart gives its holes), each placed by its line's matrix - minus what SNAP_CLEAR removes, plus its
own shadow lines. A point survives a scaled reference only when its scale allows it, a mirrored one only when its
mirror is "cor" (the default of cylinders). Positions and orientations stay in LDU in the part's frame; the editor
turns them into its own (points.py). No bpy: tested with system Python (tests/test_ldraw_snap.py)."""
import importlib.util
import math
import os
import re

try:
    from . import ldraw_file
except ImportError:                                      # loaded on its own (the pure tests): its neighbour by file
    _spec = importlib.util.spec_from_file_location("rbe_ldraw_file",
                                                   os.path.join(os.path.dirname(__file__), "ldraw_file.py"))
    ldraw_file = importlib.util.module_from_spec(_spec)
    _spec.loader.exec_module(ldraw_file)

PARAMETER = re.compile(r"\[\s*([A-Za-z]+)\s*=\s*([^\]]*)\]")
META = re.compile(r"^\s*0\s+!LDCAD\s+(SNAP_[A-Z]+)\b(.*)$", re.IGNORECASE)
IDENTITY = ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))
SHAPES = ("SNAP_CYL", "SNAP_CLP", "SNAP_FGR", "SNAP_GEN", "SNAP_SPH")
FOLDERS = ("parts", "p")
DEPTH = 32


class Point:
    """One snap point: kind (SNAP_CYL ...), gender ("M" / "F"), position (LDU) and orientation (3x3 rows) in the
    part's frame, and the meta's parameters (secs, caps, id, group, ...)."""
    __slots__ = ("gender", "kind", "orientation", "params", "position")

    def __init__(self, kind, gender, position, orientation, params):
        self.kind, self.gender, self.position, self.orientation, self.params = (kind, gender, position,
                                                                                 orientation, params)

    def moved(self, rotation, offset):
        """The point through a matrix: rotation (3x3 rows) and offset."""
        return Point(self.kind, self.gender, add(apply(rotation, self.position), offset),
                     multiply(rotation, self.orientation), self.params)

    def editor_kind(self):
        """The kind the editor shows: studs (male cylinders) as knobs, holes and clips as tubes, the rest as points."""
        if self.kind == "SNAP_CYL":
            return "knob" if self.gender == "M" else "tube"
        return "tube" if self.kind == "SNAP_CLP" else "point"

    def connector(self):
        """What the point is for matching (Stufe A1, Studio's model - only what fits snaps): (kind, gender, shapes,
        group). shapes: the (variant, radius) of a cylinder's sections - R round, A axle, S square -, a clip's radius
        (default 4, a bar), a ball's radius, a finger row's radius; group: SNAP_GEN's group; a cylinder's is "" or
        our own TUBE (a point in a tube) / TAKES_TUBE (a stud that may go into one, takes_tube) - never LDCad's
        group of a cylinder, which A1 does not use."""
        params = self.params
        if self.kind == "SNAP_CYL":
            words = (params.get("secs") or "").split()
            shapes = set()
            for at in range(0, len(words) - 2, 3):
                variant = words[at].upper()
                if variant in ("R", "A", "S"):
                    try:
                        shapes.add((variant, round(float(words[at + 1]), 3)))
                    except ValueError:
                        pass
            return self.kind, self.gender, frozenset(shapes), params.get(TUBE_KEY, "")
        radius = numbers(params.get("radius"), 1, (4.0 if self.kind == "SNAP_CLP" else 0.0,))[0]
        return self.kind, self.gender, frozenset({("R", round(radius, 3))}), (params.get("group") or "").lower()


def fits(held, target):
    """Whether a held point (connector()) may go onto a target point: male onto female of a matching shape - a round
    peg into a round hole of its radius, an axle into an axle hole or a round hole of its radius (it turns there),
    never a round peg into an axle hole; a round peg into a square hole of its radius (LDCad describes the bottom of
    1-wide parts square, S 6 - a stud goes in there: Briefing 004, 07:09, 772 on 3003; LDCad's own page names the
    variants but no rule, https://www.melkert.net/LDCad/tech/meta); a bar (round, radius of the clip) into a clip;
    fingers onto fingers, balls into sockets of the same radius; generic shapes only within their group. A tube point
    takes only a stud alone in its direction on its part (TAKES_TUBE, takes_tube), then by the round rule. A
    connector of None (no type: a Mecabricks part) fits everything."""
    if held is None or target is None:
        return True
    kind, gender, shapes, group = held
    other_kind, other_gender, other_shapes, other_group = target
    if "SNAP_CYL" in (kind, other_kind) and TUBE in (group, other_group) and TAKES_TUBE not in (group, other_group):
        return False
    if gender == other_gender and kind != "SNAP_FGR":
        return False
    if {kind, other_kind} == {"SNAP_CLP", "SNAP_CYL"}:
        clip, bar = (held, target) if kind == "SNAP_CLP" else (target, held)
        return bar[1] == "M" and any(variant == "R" and abs(r - radius) < 0.01 for variant, r in bar[2]
                                     for _v, radius in clip[2])
    if kind != other_kind:
        return False
    if kind == "SNAP_GEN":
        return group == other_group
    if kind == "SNAP_FGR":
        return gender != other_gender and shapes == other_shapes
    if kind == "SNAP_SPH":
        return shapes == other_shapes
    male, female = (shapes, other_shapes) if gender == "M" else (other_shapes, shapes)
    for variant, radius in male:
        for hole, hole_radius in female:
            if abs(radius - hole_radius) < 0.01 and (variant == hole or (variant == "A" and hole == "R")
                                                     or (variant == "R" and hole == "S")):
                return True
    return False


GAP = 20.0                                               # LDU between the centres of two neighbouring studs
TUBE_KEY = "rb_tube"         # our own parameter of a point (LDCad's are letters only, PARAMETER): its connector group
TUBE, TAKES_TUBE = "tube", "takes tube"
# The tube primitives "Stud Tube Open" of the LDraw library with a plain open end: inner radius 6, from y 0 to y -4
# of their own frame, open at y -4 (p\stud4.dat; with fillets to the walls stud4f*.dat, without base edges
# stud4a.dat, with a longer hole stud4h.dat). Not the sloped stud4s*.dat (no flat end a stud could sit on), not
# stud4o*.dat (the shadow library gives that one its own point).
TUBES = re.compile(r"^(?:.*/)?stud4(?:a|h|f[1-5][nsw])?\.dat$")
TUBE_END = (0.0, -4.0, 0.0)
STUD_HOLE = ("SNAP_CYL", "F", frozenset({("R", 6.0)}), "")      # a plain round hole of stud size, for stud_sized
STUD = ("SNAP_CYL", "M", frozenset({("R", 6.0)}), "")           # a plain stud, for the holes a tube point would repeat


def is_stud(point):
    """A stud: a male round cylinder of radius 6 LDU."""
    return point.kind == "SNAP_CYL" and point.gender == "M" and ("R", 6.0) in point.connector()[2]


def gaps(points):
    """A female point R 8 in the middle of every square of four studs (Briefing 004, 07:49-08:15: a round 1 x 1
    brick goes between four studs). LDCad gives the round brick's bottom a male ring R 8 but the plate no point for the
    gap; the gap between four studs 20 LDU apart is 14.1 - 6 = 8.1 LDU wide. Made from the studs - our own modular
    logic, no foreign data. The point lies at the studs' foot, turned as they are."""
    studs = [p for p in points if is_stud(p)]
    where = {tuple(round(v, 2) for v in p.position) for p in studs}
    made = []
    for stud in studs:
        u = apply(stud.orientation, (GAP, 0.0, 0.0))
        v = apply(stud.orientation, (0.0, 0.0, GAP))
        corners = [add(stud.position, u), add(stud.position, v), add(add(stud.position, u), v)]
        if all(tuple(round(c, 2) for c in corner) in where for corner in corners):
            centre = add(stud.position, tuple((a + b) / 2.0 for a, b in zip(u, v, strict=True)))
            made.append(Point("SNAP_CYL", "F", centre, stud.orientation,
                              {"secs": "R 8 4", "id": "between", "gender": "F"}))
    return unique(made)


def tube_point(rotation, offset):
    """The point in a tube primitive placed by a type 1 line (rotation 3x3 rows, offset); None for a tube scaled
    across (its hole no longer of stud size). Debriefing C8, 16:34-17:09: under a 4 x 12 plate „da fehlt natürlich
    dann auch noch ein Punkt in der Mitte der Noppen“ - a stud goes into the tube between four stud places. The shadow
    library gives stud4.dat no point (its meta is commented out, p\\stud4.dat line 10: LDCad lacks multi-matching), so
    the point comes from the tube in the part's own file - our own rule, no Studio data. It lies at the tube's open
    end, which is the part's bottom face (3001: y 24, 3020: y 8), turned like the anti-studs there - its hole along
    its -Y into the part -, so a stud's base lands flush with the bottom face."""
    across = [tuple(rotation[i][j] for i in range(3)) for j in (0, 2)]
    if any(abs(math.sqrt(sum(v * v for v in column)) - 1.0) > 1e-3 for column in across):
        return None
    inward = apply(rotation, tuple(-v for v in TUBE_END))      # from the open end into the part
    length = math.sqrt(sum(v * v for v in inward))
    if length < 1e-6:
        return None
    y_axis = tuple(-v / length for v in inward)
    x_axis = across[0]
    z_axis = (x_axis[1] * y_axis[2] - x_axis[2] * y_axis[1], x_axis[2] * y_axis[0] - x_axis[0] * y_axis[2],
              x_axis[0] * y_axis[1] - x_axis[1] * y_axis[0])
    orientation = tuple((x_axis[i], y_axis[i], z_axis[i]) for i in range(3))
    return Point("SNAP_CYL", "F", add(apply(rotation, TUBE_END), offset), orientation,
                 {"secs": f"R 6 {round(length, 3):g}", "id": "tube", "gender": "F", TUBE_KEY: TUBE})


def is_tube(connector):
    """Whether a connector is a tube point's: a special case that gives way to a regular point as near as it
    (legomove.nearest_fit, snap.nearest; user, 30.10.2026: „Die Noppe in die Röhre ist natürlich ein Sonderfall.“)."""
    return connector is not None and connector[0] == "SNAP_CYL" and connector[3] == TUBE


def stud_sized(point):
    """A male cylinder that a round hole of stud size takes by the regular rule: a stud, a pin or axle of radius 6."""
    return point.kind == "SNAP_CYL" and point.gender == "M" and fits(point.connector(), STUD_HOLE)


def takes_tube(points):
    """The indices of a part's points that may go into a tube - the one place that decides it, so it can be widened
    without touching the rest. User, 30.10.2026: „Das geht nur mit 1x1 Steinen.“ - „Oder Connectors“ - „Jedes Teil,
    das an dieser Stelle nur eine einzelne noppengroße Verbindung hat (z. B. Technic-Pin-Verbinder mit einem Ende,
    Teile mit einer Noppe an einer Seite)“. Decided per connection: a stud-sized male point (stud_sized: a stud, a pin
    or axle of radius 6) whose direction - its frame's Y, scale taken out, rounded to two decimals (well under a
    degree) - no other stud-sized male point of the part shares. So 3005's stud, 87087's top stud and its side stud,
    3705's axle may; 3004's two studs and 3001's eight may not. From the part's own points of the shadow library,
    never by part numbers; one pass over the points (a 48 x 48 baseplate is asked once, without a pairwise search)."""
    directions = {}
    for index, point in enumerate(points):
        if stud_sized(point):
            axis = tuple(point.orientation[i][1] for i in range(3))
            length = math.sqrt(sum(v * v for v in axis)) or 1.0
            directions.setdefault(tuple(round(v / length, 2) + 0.0 for v in axis), []).append(index)
    return {found[0] for found in directions.values() if len(found) == 1}


def unique(points):
    """The points without repeats: a part that gets the same hole through two references (3003's bottom three
    times, Briefing 004) shows it once. The first of equal points stays, so the order of the others is kept."""
    seen, kept = set(), []
    for point in points:
        key = (point.kind, point.gender, tuple(round(v, 3) for v in point.position),
               tuple(tuple(round(v, 4) for v in row) for row in point.orientation),
               tuple(sorted(point.params.items())))
        if key not in seen:
            seen.add(key)
            kept.append(point)
    return kept


def parse(line):
    found = META.match(line)
    if not found:
        return None
    return found.group(1).upper(), {key.lower(): value.strip() for key, value in PARAMETER.findall(found.group(2))}


def numbers(text, count, default):
    try:
        values = [float(v) for v in (text or "").split()]
    except ValueError:
        return default
    return tuple(values) if len(values) == count else default


def rows_of(text):
    flat = numbers(text, 9, None)
    return IDENTITY if flat is None else (flat[0:3], flat[3:6], flat[6:9])


def apply(rows, vector):
    return tuple(sum(rows[i][k] * vector[k] for k in range(3)) for i in range(3))


def multiply(a, b):
    return tuple(tuple(sum(a[i][k] * b[k][j] for k in range(3)) for j in range(3)) for i in range(3))


def add(a, b):
    return tuple(x + y for x, y in zip(a, b))


def grid_offsets(text):
    """[(x, y, z)] of a grid, an optional C before a count centring that axis on pos:
        "Xcnt Zcnt Xstep Zstep"                    across the shape (the usual form, "C 4 C 2 20 20")
        "Xcnt Ycnt Zcnt Xstep Ystep Zstep"         also along it (52 lines of the library, "1 C 2 1 0 46 0")"""
    if not text:
        return [(0.0, 0.0, 0.0)]
    words, values, centred = text.split(), [], []
    middle = False
    for word in words:
        if word.upper() == "C":
            middle = True
            continue
        values.append(float(word))
        centred.append(middle)
        middle = False
    axes_count = 3 if len(values) >= 6 else 2
    counts, steps = values[:axes_count], (values[axes_count:2 * axes_count] + [0.0] * 3)[:axes_count]
    axes = []
    for count, middle, step in zip(counts, centred, steps):
        count = max(int(count), 1)
        first = -(count - 1) * step / 2 if middle else 0.0
        axes.append([first + i * step for i in range(count)])
    if axes_count == 2:
        axes.insert(1, [0.0])
    return [(x, y, z) for x in axes[0] for y in axes[1] for z in axes[2]]


def shape_points(kind, params, rotation=IDENTITY, offset=(0.0, 0.0, 0.0)):
    """The points of one shadow line (a grid gives several), placed by rotation and offset."""
    position = numbers(params.get("pos"), 3, (0.0, 0.0, 0.0))
    orientation = rows_of(params.get("ori"))
    gender = (params.get("gender") or params.get("genderofs") or "M")[:1].upper()
    if kind == "SNAP_CLP":
        gender = "F"
    out = []
    grid = grid_offsets(params.get("grid")) if kind == "SNAP_CYL" else [(0.0, 0.0, 0.0)]
    for step in grid:
        place = add(position, apply(orientation, step))
        out.append(Point(kind, gender, place, orientation, params).moved(rotation, offset))
    return out


def shape_of(matrix):
    """(scaled, mirrored) of a 3x3 matrix."""
    columns = [[matrix[i][j] for i in range(3)] for j in range(3)]
    scaled = any(abs(math.sqrt(sum(v * v for v in column)) - 1.0) > 1e-3 for column in columns)
    a, b, c = matrix
    determinant = (a[0] * (b[1] * c[2] - b[2] * c[1]) - a[1] * (b[0] * c[2] - b[2] * c[0])
                   + a[2] * (b[0] * c[1] - b[1] * c[0]))
    return scaled, determinant < 0


def survives(point, scaled, mirrored):
    """Whether an inherited point stays through a scaled or mirrored reference."""
    if scaled and point.params.get("scale", "none").lower() == "none":
        return False
    default = "cor" if point.kind == "SNAP_CYL" else "none"
    return not (mirrored and point.params.get("mirror", default).lower() == "none")


class Library:
    def __init__(self, shadow, roots):
        self.shadow = shadow
        self.roots = [root for root in roots if root]
        self._points = {}
        self._tubes = {}
        self._own = {}

    def find(self, folder_roots, name):
        relative = name.replace("\\", "/")
        for root in folder_roots:
            for folder in FOLDERS:
                path = os.path.join(root, folder, relative)
                if os.path.isfile(path):
                    return path
        return None

    def own(self, name):
        """(the shadow file's shape lines, its clears, its includes) for a file name."""
        key = ldraw_file.key(name)
        if key not in self._own:
            shapes, clears, includes = [], [], []
            path = self.find([self.shadow], name) if self.shadow else None
            if path:
                with open(path, encoding="utf-8", errors="replace") as handle:
                    for line in handle:
                        found = parse(line)
                        if found is None:
                            continue
                        kind, params = found
                        if kind in SHAPES:
                            shapes.append((kind, params))
                        elif kind == "SNAP_CLEAR":
                            clears.append(params.get("id", ""))
                        elif kind == "SNAP_INCL":
                            includes.append(params)
            self._own[key] = (shapes, clears, includes)
        return self._own[key]

    def own_points(self, name):
        """The points a shadow file gives by itself: its shapes and what it includes (one level)."""
        shapes, _clears, includes = self.own(name)
        out = [p for kind, params in shapes for p in shape_points(kind, params)]
        for params in includes:
            ref = params.get("ref")
            if not ref:
                continue
            position = numbers(params.get("pos"), 3, (0.0, 0.0, 0.0))
            orientation = rows_of(params.get("ori"))
            included = [p for kind, inner in self.own(ref)[0] for p in shape_points(kind, inner)]
            for step in grid_offsets(params.get("grid")):
                offset = add(position, apply(orientation, step))
                out += [p.moved(orientation, offset) for p in included]
        return out

    def points(self, name, depth=0):
        """The points of an LDraw file by name ("3001.dat", "s\\3001s01.dat", "stud.dat"), cached."""
        key = ldraw_file.key(name)
        if key in self._points:
            return self._points[key]
        self._points[key] = []                           # a file that references itself ends here
        self._tubes[key] = []
        inherited, tubes = [], []
        path = self.find(self.roots, name) if depth < DEPTH else None
        if path:
            with open(path, "rb") as handle:
                document = ldraw_file.parse(handle.read())
            for ref in (r for sub in document.files[:1] for r in sub.refs):
                matrix = ldraw_file.matrix_of(ref.numbers)
                rotation = tuple(tuple(row[:3]) for row in matrix[:3])
                offset = tuple(row[3] for row in matrix[:3])
                scaled, mirrored = shape_of(rotation)
                inherited += [p.moved(rotation, offset) for p in self.points(ref.target, depth + 1)
                              if survives(p, scaled, mirrored)]
                target = ldraw_file.key(ref.target)
                if TUBES.match(target):
                    tubes += [p for p in (tube_point(rotation, offset),) if p is not None]
                else:
                    tubes += [p.moved(rotation, offset) for p in self._tubes.get(target, [])
                              if survives(p, scaled, mirrored)]
        _shapes, clears, _includes = self.own(name)
        if "" in clears:
            inherited, tubes = [], []
        elif clears:
            gone = {c.lower() for c in clears}
            inherited = [p for p in inherited if p.params.get("id", "").lower() not in gone]
            tubes = [p for p in tubes if p.params.get("id", "").lower() not in gone]
        self._points[key] = unique(inherited + self.own_points(name))
        self._tubes[key] = unique(tubes)
        return self._points[key]

    def tubes(self, name):
        """The tube points of an LDraw file (tube_point), inherited through its type 1 lines like points() and
        cleared with them, but kept apart: points() stays what the shadow library describes."""
        self.points(name)
        return self._tubes.get(ldraw_file.key(name), [])

    def part_points(self, name):
        """The points of a part as the editor offers them: its own and inherited ones, plus the points between four
        studs (gaps) and the points in its tubes (tubes; none where the shadow library already has a hole a stud
        goes into - 3022's square S 16 under its middle is no such hole, so its tube point stays), the stud-sized
        connections takes_tube names marked TAKES_TUBE. Kept apart from points(): a sub-file's points are inherited
        without them, and a part's gaps and its tube marks are made once from all its points. The tube
        points come last, so the regular points keep their indices."""
        key = ("part", ldraw_file.key(name))
        if key not in self._points:
            found = self.points(name)
            single = takes_tube(found)
            found = [Point(p.kind, p.gender, p.position, p.orientation, {**p.params, TUBE_KEY: TAKES_TUBE})
                     if i in single else p for i, p in enumerate(found)]
            holes = {tuple(round(v, 2) for v in p.position) for p in found if fits(STUD, p.connector())}
            tubes = [p for p in self.tubes(name) if tuple(round(v, 2) for v in p.position) not in holes]
            self._points[key] = found + gaps(found) + tubes
        return self._points[key]
