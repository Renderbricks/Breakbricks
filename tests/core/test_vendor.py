import hashlib
import json
import os
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PACKAGE = os.path.join(ROOT, "breakbricks")
with open(os.path.join(PACKAGE, "vendor", "VENDORED.json"), encoding="utf-8") as _handle:
    RECORD = json.load(_handle)


def sha256(path):
    with open(path, "rb") as handle:
        return hashlib.sha256(handle.read()).hexdigest()


def test_copies_match_manifest():
    assert len(RECORD["files"]) == 6
    for name, digest in RECORD["files"].items():
        assert sha256(os.path.join(PACKAGE, name)) == digest, name


def test_copies_match_editor_checkout():
    if not os.path.isdir(os.path.join(ROOT, RECORD["source"])):
        pytest.skip("no Renderbricks checkout beside this repository")
    for name, digest in RECORD["files"].items():
        source = RECORD["source"] if name.startswith("vendor/") else RECORD["list_source"]
        assert sha256(os.path.join(ROOT, source, os.path.basename(name))) == digest, \
            f"editor module changed: run tools/sync_vendor.py, then the Stage B tests ({name})"


def test_copies_load_without_bpy():
    code = ("import sys, vendor\n"
            "for n in ('zmbx', 'mb_to_ldraw', 'ldraw_snap', 'ldraw_file'): vendor.load(n)\n"
            "assert 'bpy' not in sys.modules\n")
    subprocess.run([sys.executable, "-c", code], check=True, cwd=PACKAGE)
