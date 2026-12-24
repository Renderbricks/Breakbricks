"""Two ways to a model: the button that starts the Mecabricks add-on - here a stand-in for it -, and the practice model
that comes with the add-on."""
import os
import shutil

import bpy
import layout_trace
import pytest

import breakbricks
from breakbricks.bl import guide, job, panel, scene, start


class IMPORT_MECABRICKS_OT_zmbx(bpy.types.Operator):
    """Leaves what the real one leaves: an Empty called Empty, active, with the parts below it"""
    bl_idname = "import_mecabricks.zmbx"
    bl_label = "Mecabricks (.zmbx)"
    filepath: bpy.props.StringProperty()
    does = "import"

    def execute(self, context):
        if self.does == "fail":
            raise ValueError("no model in it")
        if self.does == "import":
            empty = bpy.data.objects.new("Empty", None)
            part = bpy.data.objects.new("part", bpy.data.meshes.new("part"))
            part.parent = empty
            for ob in (empty, part):
                context.collection.objects.link(ob)
            context.view_layer.objects.active = empty
        return {"FINISHED"}


@pytest.fixture
def importer():
    bpy.ops.wm.read_homefile(use_empty=True)
    cls = IMPORT_MECABRICKS_OT_zmbx
    original = cls.execute
    cls.does = "import"
    bpy.utils.register_class(cls)
    yield cls
    start.unwatch()
    cls.execute = original
    bpy.utils.unregister_class(cls)


def bring(path):
    assert bpy.ops.import_mecabricks.zmbx(filepath=str(path)) == {"FINISHED"}
    return bpy.context.view_layer.objects.active


# -- the import -------------------------------------------------------------------------------------------------------
def test_an_import_enters_its_file(importer, tmp_path, monkeypatch):
    asked, original, imported = [], importer.execute, start.imported
    monkeypatch.setattr(start, "imported", lambda *args: asked.append(imported(*args)))
    start.watch_import()
    assert importer.execute is not original
    empty = bring(tmp_path / "Castle.zmbx")
    assert empty.breakbricks.zmbx_path == str(tmp_path / "Castle.zmbx") and os.path.isabs(empty.breakbricks.zmbx_path)
    assert scene.active_model(bpy.context) == empty
    assert importer.execute is original and asked == [str(tmp_path / "Castle.blend")]


def test_a_saved_file_is_not_asked_for_again(importer, tmp_path):
    known = {ob.session_uid for ob in bpy.data.objects}
    empty = bring(tmp_path / "Castle.zmbx")
    bpy.ops.wm.save_as_mainfile(filepath=str(tmp_path / "scene.blend"))
    empty = bpy.data.objects[empty.name]
    assert start.imported(bpy.context, str(tmp_path / "Castle.zmbx"), {"FINISHED"}, known) is None
    assert empty.breakbricks.zmbx_path


def test_a_cancelled_dialog_changes_nothing(importer):
    original = importer.execute
    start.watch_import()
    wrapper = importer.execute
    start.watch_import()                                    # pressed again: not wrapped twice
    assert importer.execute is wrapper
    start.unwatch()
    assert importer.execute is original


def test_two_imports_of_one_file(importer, tmp_path):
    found = []
    for _ in range(2):
        start.watch_import()
        found.append(bring(tmp_path / "Castle.zmbx"))
    assert found[0] != found[1] and all(empty.breakbricks.zmbx_path for empty in found)
    found[0].breakbricks.zmbx_path = "//mine.zmbx"
    bpy.context.view_layer.objects.active = found[0]
    start.imported(bpy.context, str(tmp_path / "Castle.zmbx"), {"FINISHED"}, set())
    assert found[0].breakbricks.zmbx_path == "//mine.zmbx"


def test_an_import_that_fails_or_brings_nothing(importer, tmp_path):
    original = importer.execute
    before = bring(tmp_path / "Old.zmbx")
    importer.does = "fail"
    start.watch_import()
    with pytest.raises(RuntimeError, match="no model in it"):
        bpy.ops.import_mecabricks.zmbx(filepath=str(tmp_path / "Castle.zmbx"))
    assert importer.execute is original and not before.breakbricks.zmbx_path
    importer.does = "nothing"
    start.watch_import()
    assert bring(tmp_path / "Castle.zmbx") == before and not before.breakbricks.zmbx_path


def test_another_add_on_may_wrap_the_importer_too(importer, tmp_path):
    start.watch_import()
    ours = importer.execute

    def theirs(self, context):
        return ours(self, context)
    importer.execute = theirs
    first = bring(tmp_path / "Castle.zmbx")
    assert first.breakbricks.zmbx_path and importer.execute is theirs
    assert not bring(tmp_path / "Tower.zmbx").breakbricks.zmbx_path         # ours only hands on now
    start.watch_import()
    assert bring(tmp_path / "Tower.zmbx").breakbricks.zmbx_path


def test_switching_off_gives_the_importer_back(importer):
    original = importer.execute
    start.watch_import()
    breakbricks.unregister()
    assert importer.execute is original
    assert start.on_load not in bpy.app.handlers.load_post
    breakbricks.register()
    assert bpy.app.handlers.load_post.count(start.on_load) == 1


def test_the_buttons_with_and_without_the_importer(importer):
    trace = layout_trace.trace(start.draw, bpy.context)
    assert layout_trace.operators(trace) == ["import_mecabricks", "practice_open"]
    assert bpy.ops.breakbricks.import_mecabricks.poll()
    about = bpy.types.BREAKBRICKS_OT_import_mecabricks.description
    assert "no importer of its own" in about(bpy.context, None)
    bpy.utils.unregister_class(importer)
    try:
        trace = layout_trace.trace(start.draw, bpy.context)
        assert layout_trace.labels(trace) == ["Needs the Mecabricks add-on", "(Lite or Advanced), enabled"]
        assert [e[4]["url"] for e in trace if e[2] == ["wm.url_open"]] == [url for _, url in start.MECABRICKS_SHOP]
        assert not bpy.ops.breakbricks.import_mecabricks.poll() and "Needs" in about(bpy.context, None)
    finally:
        bpy.utils.register_class(importer)


# -- the practice model -----------------------------------------------------------------------------------------------
def test_the_practice_model_is_opened_as_a_copy(tmp_path):
    before = os.stat(start.SOURCE)
    assert bpy.ops.breakbricks.practice_open(filepath=str(tmp_path / "ship")) == {"FINISHED"}
    assert os.path.samefile(bpy.data.filepath, tmp_path / "ship.blend") and start.Pending.path is None
    after = os.stat(start.SOURCE)
    assert (before.st_size, before.st_mtime_ns) == (after.st_size, after.st_mtime_ns)
    models = {scene.model_of(ob) for ob in bpy.context.scene.objects if ob.type == "MESH"}
    assert [model.name for model in models] == ["Galaxy Explorer 928"]
    assert "CC BY 2.0" in bpy.data.texts["CREDITS"].as_string()


def test_the_sidebar_shows_after_opening(tmp_path):
    def views():
        return [area.spaces.active for screen in bpy.data.screens for area in screen.areas if area.type == "VIEW_3D"]
    shutil.copyfile(start.SOURCE, tmp_path / "ship.blend")
    bpy.ops.wm.open_mainfile(filepath=str(tmp_path / "ship.blend"))
    for view in views():
        view.show_region_ui = False
    start.on_load()                                         # not a file the button opened
    assert views() and not any(view.show_region_ui for view in views())
    start.Pending.path = bpy.data.filepath
    start.on_load()
    assert all(view.show_region_ui for view in views())


def test_the_tab_is_set_once_the_sidebar_knows_it(monkeypatch):
    """Without a window no sidebar is drawn: stand-ins for Blender's regions"""
    from types import SimpleNamespace as One

    class Region:
        type, drawn, tab = "UI", False, "Tool"

        def tag_redraw(self):
            pass

        @property
        def active_panel_category(self):
            return self.tab

        @active_panel_category.setter
        def active_panel_category(self, name):
            if not self.drawn:                              # what Blender 5.3 says before the first drawing
                raise AttributeError('attribute "active_panel_category" from "Region" is read-only')
            self.tab = name
    region = Region()
    view = One(type="VIEW_3D", regions=[One(type="WINDOW"), region])
    windows = [One(screen=One(areas=[One(type="OUTLINER"), view]))]
    monkeypatch.setattr(start, "bpy", One(context=One(window_manager=One(windows=windows))))
    monkeypatch.setattr(start.Pending, "looks", 3)
    assert start.to_our_tab() == 0.1                        # look again
    region.drawn = True
    assert start.to_our_tab() is None and region.tab == panel.BREAKBRICKS_PT_main.bl_category
    region.drawn = False
    assert start.to_our_tab() is None                       # it gives up


def test_places_the_practice_model_cannot_go(tmp_path):
    inside = os.path.join(start.PACKAGE, "practice", "mine.blend")
    with pytest.raises(RuntimeError, match="add-on's folder"):
        bpy.ops.breakbricks.practice_open(filepath=inside)
    assert not os.path.exists(inside)
    bpy.ops.breakbricks.practice_open(filepath=str(tmp_path / "ship.blend"))
    kept = os.stat(tmp_path / "ship.blend").st_mtime_ns
    with pytest.raises(RuntimeError, match="open in Blender"):
        bpy.ops.breakbricks.practice_open(filepath=str(tmp_path / "ship.blend"))
    assert os.stat(tmp_path / "ship.blend").st_mtime_ns == kept
    with pytest.raises(RuntimeError, match="could not be copied"):
        bpy.ops.breakbricks.practice_open(filepath=str(tmp_path / "nowhere" / "ship.blend"))


def test_no_other_file_while_a_job_runs(monkeypatch):
    assert bpy.ops.breakbricks.practice_open.poll()
    monkeypatch.setattr(job.State, "running", True)
    assert not bpy.ops.breakbricks.practice_open.poll()


def test_the_guide_stays_open_when_a_file_is_opened(tmp_path):
    try:
        bpy.ops.breakbricks.guide_start()
        bpy.ops.breakbricks.guide_nav(delta=1)
        bpy.ops.breakbricks.practice_open(filepath=str(tmp_path / "ship.blend"))
        assert guide.State.active and guide.State.step == 1
        bpy.ops.wm.read_homefile(use_empty=True)
        assert guide.State.active and guide.State.step == 1
    finally:
        guide.State.active, guide.State.step = False, 0
