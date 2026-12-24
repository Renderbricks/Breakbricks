"""How a model gets into the scene: the button that starts the Mecabricks add-on, and the practice model that comes with
Breakbricks.

The import itself belongs to the Mecabricks add-on. Its execute is wrapped for one import, so that the new model gets its
.zmbx entered the moment it is there; afterwards the importer is as it was."""
import os
import shutil
import traceback

import bpy
from bpy.app.handlers import persistent
from bpy.props import BoolProperty, StringProperty

from . import job, scene

IMPORTER = "IMPORT_MECABRICKS_OT_zmbx"
MECABRICKS_SHOP = (("Mecabricks Lite (free)", "https://www.mecabricks.com/en/shop/product/2"),
                   ("Mecabricks Advanced (paid)", "https://www.mecabricks.com/en/shop/product/4"),
                   ("Mecabricks shop", "https://www.mecabricks.com/en/shop"))
PACKAGE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PRACTICE = "Breakbricks_Practice_1_Galaxy_Explorer.blend"
SOURCE = os.path.join(PACKAGE, "practice", PRACTICE)
TAB = "Breakbricks"                                 # bl_category of the panel


# -- the import -------------------------------------------------------------------------------------------------------
class Watch:
    """The wrapper around the importer's execute while an import is awaited"""
    live, wrapper, cls, original = False, None, None, None


def importer_available():
    """Mecabricks Lite or Advanced is enabled"""
    return hasattr(bpy.types, IMPORTER)


def watch_import():
    """Wrap the importer's execute: the next import that runs is ours"""
    cls = getattr(bpy.types, IMPORTER, None)
    if cls is None or (Watch.live and cls.execute is Watch.wrapper):
        return
    original = cls.execute

    def execute(self, context):                     # Blender wants a plain function with these arguments
        if not (Watch.live and Watch.wrapper is execute):
            return original(self, context)          # another add-on has wrapped this one: only hand on
        known = {ob.session_uid for ob in bpy.data.objects}
        Watch.live = False
        try:
            result = original(self, context)
        finally:
            if cls.execute is execute:
                cls.execute = original
        try:
            path = imported(context, self.filepath, result, known)
            if path and not bpy.app.background:
                window = context.window.as_pointer() if context.window else 0
                bpy.app.timers.register(lambda: ask_to_save(path, window), first_interval=0.1)
        except Exception:                           # the import has worked: nothing here may spoil it
            traceback.print_exc()
        return result
    cls.execute = execute
    Watch.live, Watch.wrapper, Watch.cls, Watch.original = True, execute, cls, original


def unwatch():
    """The importer as it was"""
    if Watch.cls is not None and Watch.cls.execute is Watch.wrapper:
        Watch.cls.execute = Watch.original
    Watch.live, Watch.wrapper, Watch.cls, Watch.original = False, None, None, None


def imported(context, filepath, result, known):
    """Enter the file at the model an import has made. Where to save the scene, None if it is saved already"""
    empty = context.view_layer.objects.active       # the importer leaves its Empty active
    if "FINISHED" not in result or empty is None or empty.session_uid in known or not scene.is_model(empty):
        return None
    path = os.path.abspath(bpy.path.abspath(filepath))
    if not empty.breakbricks.zmbx_path:
        empty.breakbricks.zmbx_path = path
    return None if bpy.data.filepath else os.path.splitext(path)[0] + ".blend"


def ask_to_save(path, pointer):
    """Blender's save dialog with the model's name, in the window of the import"""
    windows = bpy.context.window_manager.windows
    if bpy.data.filepath or not windows:
        return
    where = {"window": next((window for window in windows if window.as_pointer() == pointer), windows[0])}
    area = next((area for area in where["window"].screen.areas if area.type == "VIEW_3D"), None)
    if area is not None:
        where.update(area=area, region=next(region for region in area.regions if region.type == "WINDOW"))
    with bpy.context.temp_override(**where):
        bpy.ops.wm.save_as_mainfile("INVOKE_DEFAULT", filepath=path)


class BREAKBRICKS_OT_import_mecabricks(bpy.types.Operator):
    bl_idname = "breakbricks.import_mecabricks"
    bl_label = "Import from Mecabricks"

    @classmethod
    def description(cls, context, properties):
        if importer_available():
            return ("Starts the Mecabricks add-on by Nicolas 'Scrubs' Jarraud to import a model (.zmbx), the same as "
                    "File > Import. Breakbricks has no importer of its own; it enters the file at the model and offers to "
                    "save the .blend file")
        return ("Needs the Mecabricks Lite (free) or Advanced (paid) add-on by Nicolas 'Scrubs' Jarraud, installed and "
                "enabled. The links below the button lead to it")

    @classmethod
    def poll(cls, context):
        return importer_available() and not job.State.running

    def execute(self, context):
        watch_import()
        bpy.ops.import_mecabricks.zmbx("INVOKE_DEFAULT")
        return {"FINISHED"}


# -- the practice model -----------------------------------------------------------------------------------------------
class Pending:
    path = None                                     # the practice file that is being opened
    looks = 0                                       # how often to_our_tab still tries


def _same(one, other):
    return os.path.normcase(os.path.abspath(one)) == os.path.normcase(os.path.abspath(other))


def _inside(path, folder):
    path, folder = (os.path.normcase(os.path.realpath(p)) for p in (path, folder))
    return path.startswith(folder + os.sep)


class BREAKBRICKS_OT_practice_open(bpy.types.Operator):
    """Save a copy of the practice model, a small spaceship, where you like and open it. It needs no importer"""
    bl_idname = "breakbricks.practice_open"
    bl_label = "Open Practice Model"
    bl_options = {"REGISTER"}                       # no undo step: another file is open afterwards

    filepath: StringProperty(subtype="FILE_PATH", options={"SKIP_SAVE"})
    check_existing: BoolProperty(default=True, options={"HIDDEN"})
    filter_glob: StringProperty(default="*.blend", options={"HIDDEN"})

    @classmethod
    def poll(cls, context):
        return not job.State.running

    def invoke(self, context, event):
        self.filepath = PRACTICE                    # the name only: Blender chooses the folder
        context.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, context):
        target = os.path.abspath(bpy.path.ensure_ext(bpy.path.abspath(self.filepath), ".blend"))
        if _inside(target, PACKAGE):
            self.report({"ERROR"}, "The practice model cannot be saved into the add-on's folder: choose another place")
            return {"CANCELLED"}
        if bpy.data.filepath and _same(target, bpy.data.filepath):
            self.report({"ERROR"}, "This file is open in Blender: choose another name")
            return {"CANCELLED"}
        try:
            shutil.copyfile(SOURCE, target)         # the content only: the add-on's folder may be read-only
        except OSError as error:
            self.report({"ERROR"}, f"The practice model could not be copied: {error}")
            return {"CANCELLED"}
        Pending.path = target
        if bpy.app.background:
            bpy.ops.wm.open_mainfile(filepath=target)
        else:                                       # with unsaved changes Blender asks first and opens afterwards
            bpy.ops.wm.open_mainfile("INVOKE_DEFAULT", filepath=target, display_file_selector=False)
        return {"FINISHED"}                         # nothing after this: another file may be open


@persistent
def on_load(*_):
    """The practice file brings its own windows: the sidebar is shown in them, on our tab"""
    path, Pending.path = Pending.path, None
    if path is None or not _same(path, bpy.data.filepath or "."):
        return
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type == "VIEW_3D":
                area.spaces.active.show_region_ui = True
    Pending.looks = 40
    if not bpy.app.background:
        bpy.app.timers.register(to_our_tab, first_interval=0.1)


def to_our_tab():
    """Timer: Blender knows the tabs of a sidebar only after it has drawn it, until then the tab cannot be set"""
    sidebars = [region for window in bpy.context.window_manager.windows for area in window.screen.areas
                if area.type == "VIEW_3D" for region in area.regions if region.type == "UI"]
    Pending.looks -= 1
    try:
        for region in sidebars:
            region.active_panel_category = TAB
            region.tag_redraw()
    except (AttributeError, TypeError):             # not drawn yet: read-only; drawn without our tab: no such value
        return 0.1 if Pending.looks > 0 else None
    return None


def draw(layout, context):
    """Two ways to a model"""
    row = layout.row()
    row.scale_y = 1.3
    row.operator("breakbricks.import_mecabricks", icon="IMPORT")
    if not importer_available():
        column = layout.column(align=True)
        column.label(text="Needs the Mecabricks add-on", icon="INFO")
        column.label(text="(Lite or Advanced), enabled", icon="BLANK1")
        for text, url in MECABRICKS_SHOP:
            column.operator("wm.url_open", text=text, icon="URL").url = url
    layout.operator("breakbricks.practice_open", icon="FILE_BLEND")


def register():
    bpy.app.handlers.load_post.append(on_load)


def unregister():
    unwatch()
    Pending.path = None
    if bpy.app.timers.is_registered(to_our_tab):
        bpy.app.timers.unregister(to_our_tab)
    bpy.app.handlers.load_post[:] = [one for one in bpy.app.handlers.load_post if one is not on_load]


CLASSES = (BREAKBRICKS_OT_import_mecabricks, BREAKBRICKS_OT_practice_open)
