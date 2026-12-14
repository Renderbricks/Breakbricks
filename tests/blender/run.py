"""Started by tools/run_blender_tests.py inside Blender: pytest comes from the repository's .venv."""
import glob
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)
sys.path.insert(1, os.path.join(ROOT, "tests"))
# at the end: Blender's own numpy comes first
sys.path += glob.glob(os.path.join(ROOT, ".venv", "Lib", "site-packages")) + glob.glob(
    os.path.join(ROOT, ".venv", "lib", "python*", "site-packages"))

import pytest  # noqa: E402 the path had to be set first

args = sys.argv[sys.argv.index("--") + 1:]
places = [a for a in args if a.endswith(".py") or "::" in a]
code = pytest.main(["-q", "-s", "-p", "no:cacheprovider", "--rootdir", ROOT, "-c", os.path.join(ROOT, "pyproject.toml"),
                    *args, *([] if places else [HERE])])
sys.stdout.flush()
os._exit(int(code))
