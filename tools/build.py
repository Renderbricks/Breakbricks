"""Build the extension zips, one per system, and the index.json of the update repository:

python tools/build.py [folder, default dist]

Uses the newest Blender. The release v<version> needs the three zips and index.json as its files; Blender reads the index
at releases/latest/download/index.json (breakbricks/bl/updates.py), so the release must not be a pre-release."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

from run_blender_tests import ROOT, blenders

RELEASES = "https://github.com/Renderbricks/Breakbricks/releases/download"


def version(source=None):
    """The version in the manifest of a copy of the add-on"""
    with open(os.path.join(source or os.path.join(ROOT, "breakbricks"), "blender_manifest.toml"), encoding="utf-8") as handle:
        return re.search(r'^version = "([^"]+)"', handle.read(), re.M)[1]


def extension(*args):
    """Blender's own extension command, with an empty user folder"""
    with tempfile.TemporaryDirectory() as user:
        return subprocess.run([blenders()[0], "--background", "--factory-startup", "--command", "extension", *args],
                              check=False, stdout=sys.stdout, stderr=subprocess.STDOUT,
                              env=dict(os.environ, BLENDER_USER_RESOURCES=user),
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).returncode


def build(out, source=None):
    """The zips of a copy of the add-on"""
    os.makedirs(out, exist_ok=True)
    with tempfile.TemporaryDirectory() as temporary:
        package = os.path.join(temporary, "breakbricks")
        shutil.copytree(source or os.path.join(ROOT, "breakbricks"), package, ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copy(os.path.join(ROOT, "LICENSE"), package)
        return extension("build", "--source-dir", package, "--output-dir", out, "--split-platforms")


def write_index(zips, target, base_url=""):
    """The index of these zips. With base_url every archive has its full address: Blender resolves "./<zip>" against the
    address of the index, and .../latest/ may have moved on by the time it downloads"""
    with tempfile.TemporaryDirectory() as stage:
        for path in zips:
            shutil.copy(path, stage)
        code = extension("server-generate", "--repo-dir", stage)
        if code:
            return code
        with open(os.path.join(stage, "index.json"), encoding="utf-8") as handle:
            index = json.load(handle)
    for entry in index["data"]:
        if base_url:
            entry["archive_url"] = f"{base_url}/{entry['archive_url'].removeprefix('./')}"
    with open(target, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(index, handle, indent=2)
        handle.write("\n")
    return 0


def wrong(index, wanted):
    """What is wrong with the index of a release, "" if nothing"""
    entries = index["data"]
    systems = [tuple(entry.get("platforms", ())) for entry in entries]
    if len(entries) != 3 or len(set(systems)) != 3 or any(len(system) != 1 for system in systems):
        return f"not one package for each of three systems: {systems}"
    others = {entry["version"] for entry in entries} - {wanted}
    return f"other versions: {others}" if others else ""


def main(out):
    out, wanted = os.path.abspath(out), version()
    if build(out):
        return 1
    # the whole name: 0.3.9-alpha is not 0.3.9
    mine = re.compile(rf"breakbricks-{re.escape(wanted)}-(windows|macos|linux)_\w+\.zip")
    zips = [os.path.join(out, name) for name in sorted(os.listdir(out)) if mine.fullmatch(name)]
    target = os.path.join(out, "index.json")
    if write_index(zips, target, f"{RELEASES}/v{wanted}"):
        return 1
    with open(target, encoding="utf-8") as handle:
        problem = wrong(json.load(handle), wanted)
    if problem:
        print("index.json:", problem, file=sys.stderr)
        return 1
    print("INDEX", target)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "dist")))
