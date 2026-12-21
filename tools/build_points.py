"""Build breakbricks/data/points.json.gz: the connection points of every LDraw part that has any.

python tools/build_points.py --shadow <LDCadShadowLibrary> --ldraw <library> [--ldraw <library> ...] [--more <library>]

The parts of the measured list come first and only from the --ldraw libraries, so that a Mecabricks model gets the same
net whatever else is added. Then follows every other part of all libraries; --more: libraries for these only.

The points are read by the editor's ldraw_snap.py (the copy under breakbricks/vendor). Nothing else reads LDCad data."""
import argparse
import csv
import gzip
import hashlib
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "breakbricks"))
import vendor  # noqa: E402
from bbcore import points  # noqa: E402

snap = vendor.load("ldraw_snap")


def length_of(point):
    """Length of a connection along its axis, LDU"""
    params = point.params
    if point.kind == "SNAP_CYL":
        words = (params.get("secs") or "").split()
        return sum(float(words[at + 2]) for at in range(0, len(words) - 2, 3))
    if point.kind == "SNAP_CLP":
        return float(snap.numbers(params.get("length"), 1, (8.0,))[0])
    if point.kind == "SNAP_FGR":
        return sum(float(word) for word in (params.get("seq") or "0").split())
    return 0.0


def points_of(library, name):
    """The points of a part as start, axis, length: the connection runs against the point's own y (LDraw: y down)"""
    out = []
    for p in library.part_points(name):
        length = length_of(p)
        centred = (p.params.get("center") or ("true" if p.kind == "SNAP_FGR" else "false")).lower() == "true"
        axis = [-row[1] for row in p.orientation]
        norm = sum(v * v for v in axis) ** 0.5
        axis = [v / norm for v in axis] if norm else [0.0, -1.0, 0.0]
        start = [v - a * length / 2 if centred else v for v, a in zip(p.position, axis, strict=True)]
        out.append(points.PartPoint(tuple(map(float, start)), tuple(map(float, axis)), length, p.connector(),
                                    p.kind, p.gender))
    return out


def commit(folder):
    return subprocess.run(["git", "-C", folder, "rev-parse", "HEAD"], check=True, capture_output=True,
                          text=True).stdout.strip()


def rows_of(library, name, connectors):
    """The points of a part as the table stores them; connectors: {connector: its number}, grows"""
    rows = []
    for p in points_of(library, name):
        if points.decode(json.loads(json.dumps(points.encode(p.connector)))) != p.connector:
            sys.exit(f"{name}: the connector {p.connector} does not survive the file")
        at = connectors.setdefault(p.connector, len(connectors))
        rows.append([round(v, 4) for v in p.start] + [round(v, 6) for v in p.axis] + [round(p.length, 4), at])
    return rows


def part_files(roots):
    """Names of all part files, without the subparts in parts/s"""
    return sorted({entry.name.lower() for root in roots for entry in os.scandir(os.path.join(root, "parts"))
                   if entry.is_file() and entry.name.lower().endswith(".dat")})


def main():
    ask = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ask.add_argument("--shadow", required=True)
    ask.add_argument("--ldraw", required=True, action="append")
    ask.add_argument("--more", action="append", default=[])
    ask.add_argument("--list", default=os.path.join(ROOT, "breakbricks", "data"))
    ask.add_argument("--out", default=os.path.join(ROOT, "breakbricks", "data", "points.json.gz"))
    args = ask.parse_args()
    library = snap.Library(args.shadow, args.ldraw)
    table = os.path.join(args.list, "parts.csv")
    with open(table, encoding="utf-8-sig", newline="") as handle:
        names = sorted({row["ldraw"] for row in csv.DictReader(handle) if row["ldraw"]})
    connectors, parts, without = {}, {}, []
    for name in names:
        rows = rows_of(library, name, connectors)
        if rows:
            parts[name] = rows
        else:
            without.append(name)
    # prints and moved parts have the points of another part: they are only named
    known, same = {}, {}
    for name, rows in parts.items():
        known.setdefault(json.dumps(rows), name)
    wide = snap.Library(args.shadow, args.ldraw + args.more)
    of_list = set(names)
    others = [name for name in part_files(args.ldraw + args.more) if name not in of_list]
    for name in others:
        rows = rows_of(wide, name, connectors)
        if not rows:
            continue
        first = known.setdefault(json.dumps(rows), name)
        if first == name:
            parts[name] = rows
        else:
            same[name] = first
    with open(table, "rb") as handle:
        digest = hashlib.sha256(handle.read()).hexdigest()
    source = {"from": "LDCad Shadow Library, Roland Melkert and contributors",
              "url": "https://github.com/RolandMelkert/LDCadShadowLibrary", "shadow_commit": commit(args.shadow),
              "licence": "CC BY-SA 4.0", "list_sha256": digest, "without_points": without,
              "all_parts": len(parts) + len(same)}
    text = json.dumps({"_source": source, "connectors": [points.encode(c) for c in connectors], "parts": parts,
                       "same": same},
                      separators=(",", ":"))
    with open(args.out, "wb") as raw, gzip.GzipFile("", "wb", 9, raw, mtime=0) as handle:     # no date: same bytes
        handle.write(text.encode("utf-8"))
    print(f"{len(parts) + len(same)} of {len(names) + len(others)} parts, {len(parts)} different, {sum(map(len, parts.values()))} points, {len(connectors)} connectors, "
          f"{len(without)} of the list without points, {os.path.getsize(args.out) / 1e6:.2f} MB")


if __name__ == "__main__":
    main()
