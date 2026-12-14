"""Build breakbricks/data/points.json.gz: the connection points of every LDraw part the measured list names.

python tools/build_points.py --shadow <LDCadShadowLibrary> --ldraw <library> [--ldraw <library> ...]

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


def main():
    ask = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ask.add_argument("--shadow", required=True)
    ask.add_argument("--ldraw", required=True, action="append")
    ask.add_argument("--list", default=os.path.join(ROOT, "breakbricks", "data"))
    ask.add_argument("--out", default=os.path.join(ROOT, "breakbricks", "data", "points.json.gz"))
    args = ask.parse_args()
    library = snap.Library(args.shadow, args.ldraw)
    table = os.path.join(args.list, "parts.csv")
    with open(table, encoding="utf-8-sig", newline="") as handle:
        names = sorted({row["ldraw"] for row in csv.DictReader(handle) if row["ldraw"]})
    connectors, parts, without = {}, {}, []
    for name in names:
        found = points_of(library, name)
        if not found:
            without.append(name)
            continue
        rows = []
        for p in found:
            if points.decode(json.loads(json.dumps(points.encode(p.connector)))) != p.connector:
                sys.exit(f"{name}: the connector {p.connector} does not survive the file")
            at = connectors.setdefault(p.connector, len(connectors))
            rows.append([round(v, 4) for v in p.start] + [round(v, 6) for v in p.axis] + [round(p.length, 4), at])
        parts[name] = rows
    with open(table, "rb") as handle:
        digest = hashlib.sha256(handle.read()).hexdigest()
    source = {"from": "LDCad Shadow Library, Roland Melkert and contributors",
              "url": "https://github.com/RolandMelkert/LDCadShadowLibrary", "shadow_commit": commit(args.shadow),
              "licence": "CC BY-SA 4.0", "list_sha256": digest, "without_points": without}
    text = json.dumps({"_source": source, "connectors": [points.encode(c) for c in connectors], "parts": parts},
                      separators=(",", ":"))
    with open(args.out, "wb") as raw, gzip.GzipFile("", "wb", 9, raw, mtime=0) as handle:     # no date: same bytes
        handle.write(text.encode("utf-8"))
    print(f"{len(parts)} parts, {sum(map(len, parts.values()))} points, {len(connectors)} connectors, "
          f"{len(without)} without points, {os.path.getsize(args.out) / 1e6:.2f} MB")


if __name__ == "__main__":
    main()
