"""Stage D: the tests that need Blender, headless, in every Blender given.

python tools/run_blender_tests.py [--newest] [pytest arguments]      --newest: only the first Blender

BREAKBRICKS_BLENDERS: blender executables, separated by the system's path separator, newest first. Without it the
newest daily of each series found by Blender Launcher is used. The add-on runs from the source folder; settings of the
user are never touched (own BLENDER_USER_RESOURCES below the temp folder)."""
import glob
import os
import re
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def blenders():
    given = os.environ.get("BREAKBRICKS_BLENDERS")
    if given:
        return given.split(os.pathsep)
    found = {}
    for path in glob.glob(os.path.expanduser("~/Desktop/Blender_Launcher/daily/blender-*/blender.exe")):
        series = re.search(r"blender-(\d+)\.(\d+)", path)
        key = int(series[1]), int(series[2])
        if key >= (5, 3) and (key not in found or os.path.getmtime(path) > os.path.getmtime(found[key])):
            found[key] = path
    return [found[key] for key in sorted(found, reverse=True)]


def run(blender, args):
    home = os.path.join(tempfile.gettempdir(), "breakbricks_tests")
    os.makedirs(home, exist_ok=True)
    env = dict(os.environ, BLENDER_USER_RESOURCES=os.path.join(home, "user"),
               RENDERBRICKS_DATA=os.path.join(home, "data"))
    command = [blender, "--background", "--factory-startup", "--disable-crash-handler", "--python-exit-code", "1",
               "--python", os.path.join(ROOT, "tests", "blender", "run.py"), "--", *args]
    return subprocess.run(command, cwd=ROOT, env=env, check=False, stdout=sys.stdout, stderr=subprocess.STDOUT,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).returncode


if __name__ == "__main__":
    found = blenders()
    if not found:
        sys.exit("no Blender found: set BREAKBRICKS_BLENDERS")
    args, codes = sys.argv[1:], []
    if "--newest" in args:
        args.remove("--newest")
        found = found[:1]
    for path in found:
        print(f"== {path}", flush=True)
        codes.append(run(path, args))
    sys.exit(max(codes))
