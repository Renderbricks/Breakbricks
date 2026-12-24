"""Breakbricks from a repository, then a newer version in it: the panel says so and Blender's own install, the one our
button calls, replaces the add-on while a job runs. Started by tools/run_update_test.py with two repositories and a folder.

Blender counts updates only with a window (bl_pkg/__init__.py), the count is set by hand here."""
import json
import os
import pathlib
import shutil
import sys

import addon_utils
import bpy

old, new, work = sys.argv[sys.argv.index("--") + 1:]
served = os.path.join(work, "served")
shutil.copytree(old, served)
with open(os.path.join(old, "index.json"), encoding="utf-8") as handle:
    before = json.load(handle)["data"][0]["version"]
url = pathlib.Path(served, "index.json").as_uri()
prefs = bpy.context.preferences
prefs.system.use_online_access = True                       # asked for by the install, for a file:// address too
bpy.ops.preferences.extension_repo_add(name="bbtest", type="REMOTE", remote_url=url, use_sync_on_startup=True)
repo = next(repo for repo in prefs.extensions.repos if repo.remote_url == url)
where = {"repo_index": -1, "repo_directory": repo.directory}
name = f"bl_ext.{repo.module}.breakbricks"


def module(path=""):
    return sys.modules[name + path]


def install():
    assert bpy.ops.extensions.package_install(**where, pkg_id="breakbricks", enable_on_install=True) == {"FINISHED"}
    if name not in prefs.addons:                            # a new repository in an empty user folder
        addon_utils.enable(name, default_set=True)
    assert name in prefs.addons
    module(".bl.updates").REPO_URL = url
    module(".bl.updates").forget()


bpy.ops.extensions.repo_sync(**where)
install()
updates = module(".bl.updates")
assert module().VERSION == before != "99.0.0-alpha"
assert updates.is_ours(updates.own_repo()) and updates.state() is None
print("INSTALLED", before)

import rapier3d  # noqa: E402,F401 loaded as after a simulation: its file must not hold up the update

ended = []


def work_going_on():
    try:
        while True:
            yield 0.5, "Frame 3 of 9"
    finally:
        ended.append(True)


running = module(".bl.job").State
running.work = work_going_on()
next(running.work)
running.running = True

shutil.rmtree(served)
shutil.copytree(new, served)
bpy.ops.extensions.repo_sync(**where)
updates.forget()
bpy.context.window_manager.extensions_updates = 1
assert updates.newest() == "99.0.0-alpha", updates.newest()  # out of three entries the one of this system
assert updates.state() == ("UPDATE", "99.0.0-alpha")
print("OFFERED", updates.state())

install()
bpy.context.window_manager.extensions_updates = 0
module(".bl.updates").forget()
assert module().VERSION == "99.0.0-alpha", module().VERSION
assert bpy.types.BREAKBRICKS_PT_main.__module__.startswith(name + ".")
assert "99.0.0-alpha" in bpy.types.BREAKBRICKS_PT_main.bl_label
assert ended == [True] and not module(".bl.job").State.running
assert module(".bl.updates").state() is None
print("UPDATED", module().VERSION)
