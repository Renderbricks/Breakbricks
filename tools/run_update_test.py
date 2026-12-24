"""An update through a repository, from installing to updating, in every Blender found: python tools/run_update_test.py

Builds this state and a copy called 99.0.0-alpha, serves both from a folder and lets Blender update from one to the
other (tests/update/ext_update.py). No window, no network, no settings of the user."""
import os
import re
import shutil
import subprocess
import sys
import tempfile

import build
from run_blender_tests import ROOT, blenders


def repository(folder, source=None):
    os.makedirs(folder)
    if build.build(folder, source):
        sys.exit("build failed")
    zips = [os.path.join(folder, name) for name in os.listdir(folder)]
    if build.write_index(zips, os.path.join(folder, "index.json")):
        sys.exit("server-generate failed")


def newer(folder):
    """A copy of the add-on as 99.0.0-alpha"""
    shutil.copytree(os.path.join(ROOT, "breakbricks"), folder, ignore=shutil.ignore_patterns("__pycache__"))
    path = os.path.join(folder, "blender_manifest.toml")
    with open(path, encoding="utf-8") as handle:
        text = handle.read()
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(re.sub(r'^version = "[^"]+"', 'version = "99.0.0-alpha"', text, flags=re.M))
    return folder


if __name__ == "__main__":
    codes = []
    with tempfile.TemporaryDirectory() as work:
        old, new = os.path.join(work, "repo_old"), os.path.join(work, "repo_new")
        repository(old)
        repository(new, newer(os.path.join(work, "source_new")))
        for number, blender in enumerate(blenders()):
            print(f"== {blender}", flush=True)
            here = os.path.join(work, f"run_{number}")
            codes.append(subprocess.run(
                [blender, "--background", "--factory-startup", "--disable-crash-handler", "--python-exit-code", "1",
                 "--python", os.path.join(ROOT, "tests", "update", "ext_update.py"), "--", old, new, here],
                check=False, stdout=sys.stdout, stderr=subprocess.STDOUT,
                env=dict(os.environ, BLENDER_USER_RESOURCES=os.path.join(here, "user")),
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).returncode)
    print("UPDATE", "failed" if any(codes) or not codes else "passed")
    sys.exit(max(codes, default=1))
