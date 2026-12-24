"""The Blender side. Everything that needs bpy lives here; bbcore does not know Blender. Start reading at panel.py:
what the user presses, from top to bottom."""
import bpy

from . import guide, job, panel, prepare_op, props, simulate_op, tools_ops

CLASSES = (*prepare_op.CLASSES, *simulate_op.CLASSES, *tools_ops.CLASSES, *guide.CLASSES,
           *panel.CLASSES)


def register():
    props.register()
    for cls in CLASSES:
        bpy.utils.register_class(cls)


def unregister():
    job.State.running = False                       # Blender ends a running job without telling it
    guide.State.active = False
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
    props.unregister()
