"""Mecabricks -> LDraw: a .zmbx model as an LDraw model file, by the measured conversion list (plan
_CLAUDE_\\editor\\docs\\plans\\2026-10-16-convert-mecabricks-to-ldraw.md). User, 15.10.2026: „Mein Ziel:
Mecabricks-Modelle auf LDraw und umgekehrt zu wandeln.“

    read_list(folder)                 (parts, colours) from parts.csv and colours.csv; ConvertError
    geometry_of(scene, part)          the Mecabricks geometry a placed part shows (its configuration's file)
    line(matrix, entry, colour)       the part's type 1 line
    convert(scene, parts, colours, name, newline="\\r\\n", file_name=None)   (the .ldr's bytes, the report)

The list says, per Mecabricks geometry, which LDraw file it is and how the two lie to each other - measured from both
meshes (_CLAUDE_\\ldraw\\mb_ldraw\\register_probe.py):

    Mecabricks mesh (mm, the part's frame, Y up) = R · C · v + t      v: an LDraw vertex of the part (LDU)
                                                                        C: LDraw -> Blender, (x, z, -y) · 0.4

A part's .zmbx matrix M (row by row, mm, Y up) puts that mesh into the model. LDraw is Y down and counts LDU: D, 180
degrees about X and 1 / 0.4. So the part's LDraw line has the turn A = D · M_rot · R · C and the position
a = D · (M_rot · t + M_pos). The turn is made orthonormal again (the files keep five decimals: a slight shear).

What does not convert is said, never guessed: a geometry without an LDraw file (missing), a fit that was measured
check (0.6-1.2 mm) or poor (over 1.2 mm) - converted and marked in the file -, a colour without an LDraw code (the
part gets 16, the main colour), a printed part (its plain part), a flexible part (bent in Mecabricks: type custom, id
flex-...; LDraw has it straight only - left out: straight, at the bent one's place, it would be wrong).
No bpy: tests/test_mb_to_ldraw.py, tools/convert_zmbx.py."""
import csv
import json
import math
import os

try:
    from . import ldraw_file
except ImportError:                                     # loaded alone (the pure tests, the tool): its sibling by path
    import importlib.util
    _spec = importlib.util.spec_from_file_location("ldraw_file", os.path.join(os.path.dirname(__file__),
                                                                              "ldraw_file.py"))
    ldraw_file = importlib.util.module_from_spec(_spec)
    _spec.loader.exec_module(ldraw_file)

LDU = 0.4                                               # mm
C = ((1.0, 0.0, 0.0), (0.0, 0.0, 1.0), (0.0, -1.0, 0.0))  # LDraw -> Blender, without the 0.4 (it cancels against D)
F = ((1.0, 0.0, 0.0), (0.0, -1.0, 0.0), (0.0, 0.0, -1.0))  # D without its 1 / 0.4: 180 degrees about X
MAIN_COLOUR = "16"
PARTS, COLOURS = "parts.csv", "colours.csv"


class ConvertError(Exception):
    """A model cannot be converted as asked. The text is shown to the user."""


def numbers_of(row, key, folder):
    """The row's turn (3 x 3) or translation_ldu (3) as finite numbers; a ConvertError naming the geometry when it is
    not (else line() would fail, or write nan, in the middle of a model). JSON lets NaN and Infinity through."""
    turn = key == "turn"
    try:
        value = json.loads(row[key])
        numbers = [[float(v) for v in values] for values in (value if turn else [value])]
    except (TypeError, ValueError):
        numbers = None
    if (numbers is None or len(numbers) != (3 if turn else 1) or any(len(values) != 3 for values in numbers)
            or not all(math.isfinite(v) for values in numbers for v in values)):
        raise ConvertError(f"the conversion list in \"{folder}\" ({PARTS}): the {'turn' if turn else 'translation'} "
                           f"of {row['mecabricks']} is not {'a 3 x 3 of' if turn else '3'} finite numbers ({row[key]})")
    return numbers if turn else numbers[0]


def read_list(folder):
    """{geometry: {"ldraw", "grade", "turn", "translation_ldu", "symmetric"}} and {Mecabricks colour id: LDraw code}.
    utf-8-sig: a list saved by Excel starts with a BOM."""
    parts, colours = {}, {}
    try:
        with open(os.path.join(folder, PARTS), encoding="utf-8-sig", newline="") as handle:
            for row in csv.DictReader(handle):
                entry = {"ldraw": row["ldraw"], "grade": row["grade"], "symmetric": row.get("symmetric") == "True"}
                if row["ldraw"]:
                    entry["turn"] = numbers_of(row, "turn", folder)
                    entry["translation_ldu"] = numbers_of(row, "translation_ldu", folder)
                parts[row["mecabricks"]] = entry
        with open(os.path.join(folder, COLOURS), encoding="utf-8-sig", newline="") as handle:
            for row in csv.DictReader(handle):
                if row["ldraw_code"]:
                    colours[int(row["mecabricks_id"])] = row["ldraw_code"]
    except (OSError, KeyError, ValueError) as error:
        raise ConvertError(f"the conversion list cannot be read from \"{folder}\" ({PARTS}, {COLOURS}: "
                           f"{type(error).__name__} {error})") from error
    return parts, colours


def geometry_of(scene, part):
    """The geometry name of a placed part: its configuration's geometry file without .json."""
    block = scene.get("configurations", {}).get(str(part.get("version")), {})
    configuration = str(part.get("configuration"))
    key = configuration if configuration.endswith(".json") else configuration + ".json"   # version 1 names it so
    name = ((block.get(key) or {}).get("geometry") or {}).get("file", "") or configuration
    return name[:-5] if name.endswith(".json") else name


def product(a, b):
    return [[sum(a[i][k] * b[k][j] for k in range(3)) for j in range(3)] for i in range(3)]


def orthonormal(rows):
    """The nearest proper turn of an almost orthonormal 3 x 3 (Gram-Schmidt on its columns): five-decimal files leave
    a shear of about 1e-5 that LDraw programs would read as a scale."""
    columns = [[rows[i][j] for i in range(3)] for j in range(3)]
    out = []
    for column in columns:
        for done in out:
            dot = sum(p * q for p, q in zip(column, done, strict=True))
            column = [p - dot * q for p, q in zip(column, done, strict=True)]
        length = sum(v * v for v in column) ** 0.5
        out.append([v / length for v in column])
    return [[out[j][i] for j in range(3)] for i in range(3)]


def line(matrix, entry, colour, newline=""):
    """The type 1 line of a part: matrix the .zmbx part's 16 numbers, entry its row of the list, colour the LDraw
    code."""
    m = [[float(v) for v in matrix[i:i + 4]] for i in (0, 4, 8, 12)]
    rotation = orthonormal([row[:3] for row in m[:3]])  # the part's turn, without the files' five-decimal shear
    position = [row[3] for row in m[:3]]
    turn = orthonormal(product(product(product(F, rotation), entry["turn"]), C))
    shift = [v * LDU for v in entry["translation_ldu"]]                  # back to mm, the list keeps LDU
    moved = [sum(rotation[i][k] * shift[k] for k in range(3)) + position[i] for i in range(3)]
    at = [sum(F[i][k] * moved[k] for k in range(3)) / LDU for i in range(3)]
    rows = [[*turn[i], at[i]] for i in range(3)]
    return ldraw_file.ref_line(colour, ldraw_file.numbers_from(rows), entry["ldraw"], newline).rstrip("\r\n") + newline


def is_flexible(part):
    """A part Mecabricks bends (hoses, flexible axles, rubber bands): its own geometry per placement."""
    return part.get("type") == "custom" and str(part.get("id", "")).startswith("flex-")


def is_print(part):
    """A printed part: its decoration carries a colour image - "color" (file version 2) or "decoration" (version 1),
    as the importer decides (loaders/part_loader.py get_material, materials/builder.py upgrade). A version-1 "bump"
    alone is relief, no print."""
    decoration = (part.get("material") or {}).get("decoration")
    return isinstance(decoration, dict) and ("color" in decoration or "decoration" in decoration)


def colour_of(part, colours, report, geometry):
    """The LDraw code of the part's first colour; an unknown one counted in colours_missing, further colours of a part
    of several (LDraw gives a part one) in colours_dropped."""
    base = (part.get("material") or {}).get("base") or []
    if len(base) > 1:
        report["colours_dropped"][geometry] = report["colours_dropped"].get(geometry, 0) + 1
    try:
        first = int(base[0]) if base else None          # many files write the id as text, "26" (the importer: str(x))
    except (TypeError, ValueError):
        first = base[0]
    if first in colours:
        return colours[first]
    report["colours_missing"][first] = report["colours_missing"].get(first, 0) + 1
    return MAIN_COLOUR


def summary(report):
    """One line for the panel and the tool."""
    text = f"{report['converted']} parts converted"
    for key, word in (("check", "to check"), ("poor", "poor fits")):
        if report[key]:
            text += f", {len(report[key])} kinds {word}"
    for key, word in (("missing", "without an LDraw part"), ("flexible", "flexible, left out")):
        count = sum(report[key].values())
        if count:
            text += f", {count} {word}"
    if report["prints"]:
        text += f", {report['prints']} prints plain"
    if report["colours_missing"]:
        text += f", {sum(report['colours_missing'].values())} in colour 16 (unknown)"
    if report["colours_dropped"]:
        text += f", {sum(report['colours_dropped'].values())} multi-colour parts in their first colour only"
    if report["symmetric_prints"]:                       # a fit either way round: a print swapped in may be wrong
        text += f", {report['symmetric_prints']} printed parts with a symmetric fit (may face 180 degrees wrong)"
    return text


def convert(scene, parts, colours, name, newline="\r\n", file_name=None):
    """The .ldr of a model (bytes) and the report: {"converted", "check": [...], "poor": [...], "missing": {geometry:
    count}, "flexible": {geometry: count}, "prints", "colours_missing": {id: count}, "colours_dropped": {geometry:
    count}, "symmetric", "symmetric_prints"}. file_name: the name the file is written as ("0 Name:"), else
    <name>.ldr."""
    clean = "_".join(name.split()) or "Model"
    out = [f"0 {name}", f"0 Name: {file_name or clean + '.ldr'}",
           "0 Author: converted from Mecabricks by Renderbricks", "0 !LDRAW_ORG Unofficial_Model"]
    report = {"converted": 0, "check": [], "poor": [], "missing": {}, "flexible": {}, "prints": 0,
              "colours_missing": {}, "colours_dropped": {}, "symmetric": 0, "symmetric_prints": 0}
    for part in scene.get("parts", []):
        geometry = geometry_of(scene, part)
        entry = parts.get(geometry)
        if is_flexible(part):                            # first: a bent part is left out with or without an entry
            report["flexible"][geometry] = report["flexible"].get(geometry, 0) + 1
            continue
        if entry is None or not entry.get("ldraw"):
            report["missing"][geometry] = report["missing"].get(geometry, 0) + 1
            continue
        printed = is_print(part)
        report["prints"] += printed
        if entry["grade"] in ("check", "poor"):
            if geometry not in report[entry["grade"]]:
                report[entry["grade"]].append(geometry)
            out.append(f"0 // Renderbricks: {entry['grade']} the fit of {geometry} ({entry['ldraw']})")
        report["symmetric"] += entry.get("symmetric", False)
        if printed and entry.get("symmetric", False):
            report["symmetric_prints"] += 1
            out.append(f"0 // Renderbricks: symmetric fit of {geometry} ({entry['ldraw']}) - a print may face 180 "
                       "degrees wrong")
        out.append(line(part["matrix"], entry, colour_of(part, colours, report, geometry)))
        report["converted"] += 1
    return (newline.join(out) + newline).encode("utf-8"), report
