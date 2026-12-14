"""Import a .zmbx with the Mecabricks importer of the Renderbricks checkout beside this repository, save it as .blend.

blender --background --factory-startup --python-exit-code 1 --python tools/make_fixture.py -- <model.zmbx> <out.blend>

The importer keeps settings in the folder RENDERBRICKS_DATA: give it a throwaway one, never the user's."""
import importlib
import os
import sys

import bpy

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
IMPORTER = os.path.join(ROOT, "..", "260925_Renderbricks", "mecabricks", "blender")


def main(model, out):
    if not os.environ.get("RENDERBRICKS_DATA"):
        sys.exit("set RENDERBRICKS_DATA to a throwaway folder first")
    for ob in list(bpy.data.objects):
        bpy.data.objects.remove(ob)
    sys.path.insert(0, os.path.abspath(IMPORTER))
    importlib.import_module("mecabricks advanced").register()
    bpy.ops.import_mecabricks.zmbx(filepath=os.path.abspath(model))
    empty = next(ob for ob in bpy.data.objects if ob.type == "EMPTY" and ob.get("mb_import"))
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath(out), compress=True)
    parts = [ob for ob in empty.children_recursive if ob.type == "MESH"]
    print("FIXTURE", out, len(parts), "parts, Empty", empty.name, "scale", tuple(empty.scale))


main(*sys.argv[sys.argv.index("--") + 1:])
