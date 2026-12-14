"""Breakbricks: LEGO models that break at their real connections. Start reading at ARCHITECTURE.md."""
import os

import tomllib

with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "blender_manifest.toml"), "rb") as _handle:
    VERSION = tomllib.load(_handle)["version"]


def register():
    from . import bl
    bl.register()


def unregister():
    from . import bl
    bl.unregister()
