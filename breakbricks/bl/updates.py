"""Updates through Breakbricks' own extension repository, after the one of Renderbricker: an index.json beside the newest
release, which Blender itself reads.

The only module that touches Blender's extension system. It reads what Blender already knows and starts Blender's own
operators: no network call, download or unpacking of its own. Where Blender's internals differ, the rows are not drawn."""
import time

import bpy

from .. import VERSION
from . import job

REPO_URL = "https://github.com/Renderbricks/Breakbricks/releases/latest/download/index.json"
REPO_NAME, PKG_ID = "Breakbricks", "breakbricks"
KEEP = 5.0                      # seconds a state counts: draw() asks often
_known = [0.0, None]            # when, state


def order(version):
    """Sort key of a semantic version: 0.3.8-alpha < 0.3.8 < 0.3.9-alpha < 0.3.9-alpha.2 < 0.3.9"""
    core, _, pre = str(version).partition("+")[0].partition("-")
    marks = tuple((0, int(mark), "") if mark.isdigit() else (1, 0, mark) for mark in pre.split(".")) if pre else ()
    return tuple(int(number) for number in core.split(".")), not pre, marks


def _same(url):
    return (url or "").strip().rstrip("/").lower()


def is_ours(repo):
    return bool(repo.use_remote_url) and _same(repo.remote_url) == _same(REPO_URL)


def own_repo():
    """The repository this copy was installed into; None for a copy that runs from a source folder"""
    way = __package__.split(".")
    if way[0] != "bl_ext":
        return None
    return next((repo for repo in bpy.context.preferences.extensions.repos if repo.module == way[1]), None)


def find_ours():
    """Our repository in the Preferences, also when it is switched off"""
    return next((repo for repo in bpy.context.preferences.extensions.repos if is_ours(repo)), None)


def newest():
    """The version in our repository as Blender knows it since its last check, or None"""
    import bl_pkg
    found = bl_pkg.repo_cache_store_ensure().refresh_remote_from_directory(directory=own_repo().directory,
                                                                         error_fn=lambda error: None)
    return getattr((found or {}).get(PKG_ID), "version", None)


def _state():
    mine = own_repo()
    if mine is None:
        return None
    if is_ours(mine):
        if not bpy.app.online_access or bpy.context.window_manager.extensions_updates <= 0:
            return None                         # Blender does not check, or knows of no update
        version = newest()
        return ("UPDATE", version) if version and order(version) > order(VERSION) else None
    ours = find_ours()
    return ("NOT_FROM_REPO", "") if ours is not None and ours.enabled else ("NO_REPO", "")


def state():
    """("UPDATE", version): a newer one is there. ("NO_REPO", ""): this copy came from a file and gets none.
    ("NOT_FROM_REPO", ""): our repository is known, this copy came from elsewhere. None: nothing to say"""
    now = time.monotonic()
    if now - _known[0] >= KEEP or not _known[0]:
        try:
            _known[:] = now, _state()
        except Exception:                       # Blender's internals differ
            _known[:] = now, None
    return _known[1]


def forget():
    _known[:] = 0.0, None


def draw_rows(layout, context):
    """At the top of the panel: what applies, mostly nothing"""
    found = state()
    if not found:
        return
    kind, version = found
    box = layout.box()
    box.enabled = not job.State.running
    column = box.column(align=True)
    if kind == "UPDATE":
        column.label(text=f"Breakbricks {version} is available", icon="IMPORT")
        # Blender's own operator, none of ours around it: the update switches this add-on off while it runs
        update = column.operator("extensions.package_install", text="Update", icon="FILE_REFRESH")
        update.repo_index = -1                  # by its folder: the index counts only repositories that are on
        update.repo_directory = own_repo().directory
        update.pkg_id = PKG_ID
    elif kind == "NO_REPO":
        column.label(text="This installation gets no updates", icon="INFO")
        if not bpy.app.online_access:
            column.label(text="Online access is off", icon="BLANK1")
        column.operator("breakbricks.add_update_repo", icon="URL")
    else:
        column.label(text="This copy gets no updates", icon="INFO")
        column.label(text="Uninstall it, then install it", icon="BLANK1")
        column.label(text="from the repository", icon="BLANK1")
        column.operator("breakbricks.open_extensions", icon="PREFERENCES")


class BREAKBRICKS_OT_add_update_repo(bpy.types.Operator):
    """Add Breakbricks' update repository to the Preferences, with Check for Updates on Startup. Then uninstall this copy
    and install Breakbricks from the repository once"""
    bl_idname = "breakbricks.add_update_repo"
    bl_label = "Add Update Repository"

    def execute(self, context):
        try:
            found = find_ours()
            if found is not None:
                found.enabled = True            # never a second one
            else:
                bpy.ops.preferences.extension_repo_add(name=REPO_NAME, type="REMOTE", remote_url=REPO_URL,
                                                       use_sync_on_startup=True)
        except Exception as error:              # whatever Blender's side says
            self.report({"ERROR"}, f"The update repository could not be added: {error}")
            return {"CANCELLED"}
        forget()
        self.report({"INFO"}, "Update repository added. Now uninstall this copy and install Breakbricks from it")
        return {"FINISHED"}


class BREAKBRICKS_OT_open_extensions(bpy.types.Operator):
    """Open the Preferences at Get Extensions, where extensions are installed and uninstalled"""
    bl_idname = "breakbricks.open_extensions"
    bl_label = "Open Extensions"

    def execute(self, context):
        context.preferences.active_section = "EXTENSIONS"
        if not bpy.app.background:
            bpy.ops.screen.userpref_show("INVOKE_DEFAULT")
        return {"FINISHED"}


CLASSES = (BREAKBRICKS_OT_add_update_repo, BREAKBRICKS_OT_open_extensions)
