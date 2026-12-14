"""Where the things of this computer lie that tests may use: model files and LDraw libraries. Nothing here is
needed for Stage A; a test that finds nothing skips and says so."""
import os

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MODELS = os.environ.get("BREAKBRICKS_MODELS") or os.path.join(
    ROOT, "..", "260925_Renderbricks", "_CLAUDE_", "materials_blender", "02_Models")
SHADOW = os.environ.get("BREAKBRICKS_SHADOW") or os.path.join(ROOT, "..", "_FORKS_", "LDCadShadowLibrary")
CORRECTIONS = os.path.join(ROOT, "..", "260920_ldraw-corrections")
LDRAW = os.environ.get("LDRAWDIR") or os.path.join(os.environ.get("PUBLIC", "/"), "Documents", "LDraw")
DATA = os.path.join(ROOT, "breakbricks", "data")


def model(name):
    for folder, _folders, files in os.walk(MODELS):
        if name in files:
            return os.path.join(folder, name)
    pytest.skip(f"no {name} under {MODELS}")


def libraries():
    for folder in (SHADOW, LDRAW):
        if not os.path.isdir(folder):
            pytest.skip(f"no library at {folder}")
    return SHADOW, [CORRECTIONS, LDRAW]
