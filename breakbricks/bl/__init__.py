"""The Blender side. Everything that needs bpy lives here; bbcore does not know Blender. Start reading at panel.py:
what the user presses, from top to bottom."""
import bpy

from . import guide, job, panel, prepare_op, props, simulate_op, start, tools_ops, updates

CLASSES = (*prepare_op.CLASSES, *simulate_op.CLASSES, *tools_ops.CLASSES, *guide.CLASSES,
           *updates.CLASSES, *start.CLASSES, *panel.CLASSES)


def register():
    other = getattr(bpy.types, "BREAKBRICKS_PT_main", None)
    if other is not None and not other.__module__.startswith(__package__ + "."):
        raise RuntimeError("Breakbricks is already enabled from another installation "
                           f"({other.__module__.rsplit('.bl.', 1)[0]}): uninstall that one under Get Extensions first")
    props.register()
    for cls in CLASSES:
        bpy.utils.register_class(cls)
    start.register()


def unregister():
    job.stop()                                      # Blender drops a running job without telling it
    guide.State.active = False
    start.unregister()
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
    props.unregister()
