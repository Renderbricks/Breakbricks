"""Core tests in the repository's own environment (.venv: pytest, numpy, rapier3d).

python tools/run_tests.py           Stage A: seconds, no models, no engine (the pre-commit check)
python tools/run_tests.py all       everything under tests/core
"""
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tests"))
from checkout import main_checkout  # noqa: E402 the path had to be set first


def main(args):
    for python in (os.path.join(home, name) for home in (ROOT, main_checkout())
                   for name in (".venv/Scripts/python.exe", ".venv/bin/python")):
        if os.path.exists(python):
            break
    else:
        sys.exit("no .venv: python -m venv .venv, then pip install pytest numpy breakbricks/wheels/<your wheel>")
    marks = [] if "all" in args else ["-x", "-m", "not models and not engine"]
    rest = [a for a in args if a != "all"] or ["tests/core"]
    return subprocess.run([python, "-m", "pytest", "-q", *marks, *rest], cwd=ROOT,
                          check=False).returncode


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
