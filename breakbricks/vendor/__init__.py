"""Unchanged copies of bpy-free modules of the Renderbricks editor (tools/sync_vendor.py; never edited here)."""
import importlib.util
import os

_FOLDER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "renderbricks_editor")
_LOADED = {}


def load(name):
    """The copied module called name, loaded once."""
    if name not in _LOADED:
        spec = importlib.util.spec_from_file_location(f"breakbricks_vendor_{name}", os.path.join(_FOLDER, name + ".py"))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        _LOADED[name] = module
    return _LOADED[name]
