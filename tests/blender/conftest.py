"""A prepared Galaxy Explorer for every test: imported once (tools/make_fixture.py), prepared once per run, opened
fresh for each test."""
import os
import shutil
import sys

import bpy
import local
import pytest

if os.environ.get("BREAKBRICKS_INSTALLED"):
    # the installed extension under the name the tests use: they must see the modules Blender has registered
    _name = os.environ["BREAKBRICKS_INSTALLED"]
    assert _name in bpy.context.preferences.addons, "the extension is not enabled"
    for _key in [key for key in sys.modules if key == _name or key.startswith(_name + ".")]:
        sys.modules["breakbricks" + _key[len(_name):]] = sys.modules[_key]
    print("testing", sys.modules["breakbricks"].__file__)
else:
    import breakbricks
    breakbricks.register()
from breakbricks.bl import updates  # noqa: E402 the installed one has to be found first

FIXTURES = os.path.join(local.MAIN, "_CLAUDE_", "models", "fixtures")


@pytest.fixture(autouse=True)
def no_update_row(monkeypatch):
    """Installed from a file, the panel would start with the row that says so"""
    monkeypatch.setattr(updates, "state", lambda: None)


class Case:
    """One opened copy of the fixture"""
    def __init__(self, folder):
        self.folder = folder
        self.empty = next(ob for ob in bpy.data.objects if ob.type == "EMPTY" and ob.get("mb_import"))
        self.settings = self.empty.breakbricks
        self.activate(self.empty)

    @property
    def parts(self):
        return sorted((ob for ob in self.empty.children if "bb_ordinal" in ob), key=lambda ob: ob["bb_ordinal"])

    @property
    def files(self):
        return os.path.join(self.folder, "breakbricks", self.settings.folder)

    def activate(self, *objects):
        for ob in bpy.context.selected_objects:
            ob.select_set(False)
        for ob in objects:
            ob.select_set(True)
        bpy.context.view_layer.objects.active = objects[0]


def open_copy(source, folder):
    """Open a copy of a .blend with the files beside it"""
    os.makedirs(folder, exist_ok=True)
    shutil.copy(source, os.path.join(folder, "shot.blend"))
    beside = os.path.join(os.path.dirname(source), "breakbricks")
    if os.path.isdir(beside):
        shutil.copytree(beside, os.path.join(folder, "breakbricks"))
    bpy.ops.wm.open_mainfile(filepath=os.path.join(folder, "shot.blend"))
    return Case(str(folder))


@pytest.fixture(scope="session")
def imported():
    path = os.path.join(FIXTURES, f"galaxy_{bpy.app.version[0]}.{bpy.app.version[1]}.blend")
    if not os.path.exists(path):
        pytest.skip(f"no {path}: tools/make_fixture.py")
    return path


@pytest.fixture(scope="session")
def zmbx():
    return local.model("10497-Galaxy-Explorer.zmbx")


@pytest.fixture
def raw(imported, tmp_path):
    """Imported, not prepared"""
    return open_copy(imported, tmp_path)


@pytest.fixture(scope="session")
def prepared_file(imported, zmbx, tmp_path_factory):
    case = open_copy(imported, tmp_path_factory.mktemp("prepared"))
    case.settings.zmbx_path = zmbx
    assert bpy.ops.breakbricks.prepare() == {"FINISHED"}
    bpy.ops.wm.save_mainfile()
    return bpy.data.filepath


@pytest.fixture
def case(prepared_file, tmp_path):
    return open_copy(prepared_file, tmp_path)
