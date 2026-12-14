"""Build the extension zips, one per system: python tools/build.py [folder, default dist]. Uses the newest Blender."""
import os
import shutil
import subprocess
import sys
import tempfile

from run_blender_tests import ROOT, blenders


def main(out):
    out = os.path.abspath(out)
    os.makedirs(out, exist_ok=True)
    with tempfile.TemporaryDirectory() as temporary:
        source = os.path.join(temporary, "breakbricks")
        shutil.copytree(os.path.join(ROOT, "breakbricks"), source, ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copy(os.path.join(ROOT, "LICENSE"), source)
        command = [blenders()[0], "--background", "--factory-startup", "--command", "extension", "build",
                   "--source-dir", source, "--output-dir", out, "--split-platforms"]
        done = subprocess.run(command, check=False, stdout=sys.stdout, stderr=subprocess.STDOUT,
                              env=dict(os.environ, BLENDER_USER_RESOURCES=os.path.join(temporary, "user")),
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return done.returncode


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "dist")))
