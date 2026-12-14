"""The shot of most tests: a ball flies through the model."""
import bpy
import numpy as np
from mathutils import Vector


def keyed(ob, path, frames):
    """Location keys at two frames, linear in between"""
    for frame, value in zip(frames, (path[0], path[-1]), strict=True):
        ob.location = value
        ob.keyframe_insert("location", frame=frame)
    for layer in ob.animation_data.action.layers:
        for strip in layer.strips:
            for bag in strip.channelbags:
                for curve in bag.fcurves:
                    for key in curve.keyframe_points:
                        key.interpolation = "LINEAR"


def box(case):
    """Lowest and highest corner of the model in the scene"""
    corners = np.array([ob.matrix_world @ Vector(c) for ob in case.parts for c in ob.bound_box])
    return corners.min(0), corners.max(0)


def ball(case, radius=0.03, frames=(10, 60), push=True, spread=3):
    """A control object, keyed along the model's longest side through its middle"""
    case.activate(case.empty)
    assert bpy.ops.breakbricks.control_add() == {"FINISHED"}
    ob = bpy.context.active_object
    low, high = box(case)
    along = int(np.argmax((high - low)[:2]))
    start = (low + high) / 2
    end = start.copy()
    start[along], end[along] = low[along] - 1.1 * radius, high[along] + 1.1 * radius
    ob.empty_display_size = radius
    ob.breakbricks_control.push, ob.breakbricks_control.spread = push, spread
    keyed(ob, (start, end), frames)
    bpy.context.scene.frame_start, bpy.context.scene.frame_end = 1, 100
    case.activate(case.empty)
    return ob


def drain(generator):
    """The value a generator returns"""
    while True:
        try:
            next(generator)
        except StopIteration as stop:
            return stop.value
