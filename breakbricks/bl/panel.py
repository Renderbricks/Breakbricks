"""The panel in the 3D view's sidebar: seven steps from top to bottom.

The sections (_model, _groups, ...) are put together from the draw_ functions; the Start Guide (guide.py) draws with the
same ones, so that a control looks alike in both."""
import json

import bpy

from .. import VERSION
from ..bbcore.constants import FORMAT
from . import bake, scene, start, updates
from .job import State

FRAGMENTS = ("fragment_size", "fragment_seed")
SIMULATE = ("substeps", "scale_feel", "friction", "hold_n", "impact")
REPAIR = ("smooth", "still_mm", "rest_mm", "slide")
SLIDERS = ("impact", "slide")


class BREAKBRICKS_UL_groups(bpy.types.UIList):
    def draw_item(self, context, layout, data, item, icon, active_data, active_property, index):
        row = layout.row(align=True)
        if item.collection is None:
            row.label(text="(deleted)", icon="ERROR")
            return
        row.label(text=item.collection.name, icon="OUTLINER_COLLECTION")
        row.prop(item, "behaviour", text="")
        row.prop(item, "anchored", text="", icon="PINNED" if item.anchored else "UNPINNED")


class BREAKBRICKS_UL_colliders(bpy.types.UIList):
    def draw_item(self, context, layout, data, item, icon, active_data, active_property, index):
        if item.collection is None:
            layout.label(text="(deleted)", icon="ERROR")
        else:
            layout.label(text=item.collection.name, icon="OUTLINER_COLLECTION")


class BREAKBRICKS_PT_main(bpy.types.Panel):
    bl_idname = "BREAKBRICKS_PT_main"
    bl_label = f"Breakbricks {VERSION}"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Breakbricks"

    def draw(self, context):
        from . import guide                     # it draws with the pieces of this module
        updates.draw_rows(self.layout, context)
        if State.running:
            self.layout.progress(factor=State.share, text=f"{State.title}: {State.text}")
            self.layout.label(text="Almost done" if State.no_return else "Esc cancels")
        if guide.State.active:
            guide.draw(self.layout, context)
            return
        self.layout.operator("breakbricks.guide_start", icon="HELP")
        empty = scene.active_model(context)
        if empty is None:
            draw_no_model(self.layout, context)
            return
        layout = self.layout.column()
        layout.enabled = not State.running
        settings = empty.breakbricks
        _model(layout.box(), empty, settings)
        if settings.summary:
            for draw in (_groups, _controls, _colliders, _simulate, _repair, _result):
                draw(layout.box(), context, empty, settings)


def draw_no_model(layout, context):
    start.draw(layout, context)
    for k, line in enumerate(scene.why_not(context)):
        layout.label(text=line, icon="BLANK1" if k else "INFO")
    if sum(ob.type == "EMPTY" and bool(ob.breakbricks.folder) for ob in context.scene.objects) > 1:
        layout.label(text="For an obstacle: a part first, then the obstacle")


def draw_settings(layout, settings, names):
    """These settings below each other, each as the panel shows it"""
    column = layout.column(align=True)
    for name in names:
        if name in SLIDERS:
            column.prop(settings, name, slider=True)
        else:
            column.prop(settings, name)


def moved_line(found):
    """What Prepare says about parts that do not stand where the .zmbx file has them, "" if there are none"""
    many = found.get("moved", 0)
    return f"{many} part{'s' if many > 1 else ''} stood elsewhere than in the file" if many else ""


def draw_prepare(layout, empty, settings):
    """The model, its file, Prepare and what it found"""
    layout.label(text=f"Model: {empty.name}", icon="OUTLINER_OB_EMPTY")
    if not bpy.data.filepath:
        layout.label(text="Save the .blend file first", icon="ERROR")
    ldraw = scene.kind_of(empty) == "ldraw"
    if ldraw:
        layout.label(text="LDraw model: its parts are read from the scene")
    else:
        layout.prop(settings, "zmbx_path")
    layout.operator("breakbricks.prepare")
    if not settings.summary:
        return
    found = json.loads(settings.summary)
    column = layout.column(align=True)
    if found.get("format") != FORMAT:
        column.label(text="Prepared by an older Breakbricks: press Prepare", icon="ERROR")
    column.label(text=f"{found['parts']} parts, {found['connections']} connections")
    if found["loose"]:
        column.label(text=f"{found['loose']} parts without a known connection")
    if found["left_out"]:
        column.label(text=f"{found['left_out']} objects are " + ("no LDraw parts" if ldraw else "not from this file"),
                     icon="ERROR")
    if moved_line(found):
        column.label(text=moved_line(found), icon="INFO")


def draw_loose(layout, settings):
    layout.prop(settings, "auto_fasten")
    layout.operator("breakbricks.select_loose")


def draw_by_hand(layout, empty):
    """The connections of the selected parts, set one by one"""
    column = layout.column(align=True)
    column.label(text="Connections of the selection")
    row = column.row(align=True)
    row.operator("breakbricks.fasten")
    row.operator("breakbricks.cut")
    row = column.row(align=True)
    row.operator("breakbricks.release_at_frame")
    row.operator("breakbricks.keep")
    by_hand = sum(len(json.loads(empty.get(name) or "[]")) for name in ("bb_break", "bb_fastened"))
    row = layout.row(align=True)
    row.label(text=f"{by_hand} set by hand")
    row.operator("breakbricks.clear_overrides")


def _list(box, kind, settings, entries, index, name, moves=False):
    row = box.row()
    row.template_list(kind, name, settings, entries, settings, index, rows=4 if moves else 2)
    column = row.column(align=True)
    column.operator(f"breakbricks.{name}_add", text="", icon="ADD")
    column.operator(f"breakbricks.{name}_remove", text="", icon="REMOVE")
    if moves:
        column.operator("breakbricks.group_move", text="", icon="TRIA_UP").up = True
        column.operator("breakbricks.group_move", text="", icon="TRIA_DOWN").up = False


def draw_groups(layout, settings):
    _list(layout, "BREAKBRICKS_UL_groups", settings, "groups", "group_index", "group", moves=True)
    layout.operator("breakbricks.group_from_selection")
    layout.prop(settings, "anchor_mode")


def draw_control(layout, context, settings):
    """The button for a new control object, and form and size of the active one. (column, object), None if the active
    object is no control object"""
    layout.operator("breakbricks.control_add", icon="ADD")
    active = context.active_object
    if active is None or not settings.controls or active.name not in settings.controls.all_objects:
        return None
    column = layout.column(align=True)
    if active.type == "EMPTY":
        column.prop(active, "empty_display_type", text="Shape")
        column.prop(active, "empty_display_size", text="Size")
    if active.type != "EMPTY" or active.empty_display_type not in ("SPHERE", "CUBE"):
        column.label(text="Only Empties as Sphere or Cube work", icon="ERROR")
    return column, active


def draw_control_behaviour(column, ob):
    """What a control object does to the parts it meets"""
    own = ob.breakbricks_control
    column.prop(own, "push")
    row = column.row()
    row.enabled = own.push
    row.prop(own, "strength")
    column.prop(own, "delay")
    row = column.column(align=True)
    row.enabled = not own.push
    row.prop(own, "spread")
    row.prop(own, "seed")


def draw_preview(layout, settings, select=True):
    """Preview Breaks and what the last preview said. select: with Select Released"""
    layout.operator("breakbricks.preview")
    found = json.loads(settings.preview or "{}")
    if "pieces" not in found:                                   # none, or one by an older version
        return
    column = layout.column(align=True)
    column.label(text=f"{found['opens']} connections open, frames {found['first']} to {found['last']}"
                 if found["opens"] else "No connection opens")
    column.label(text=f"{found['released']} parts come off in {found['pieces']} pieces, {found['anchored']} are held")
    if found["falls"]:
        column.label(text=f"{found['falls']} parts fall from the first frame", icon="ERROR")
    if found["several"]:
        column.label(text=f"{found['several']} parts are in several groups")
    if select:
        layout.operator("breakbricks.select_released")


def draw_simulate(layout):
    layout.operator("breakbricks.simulate", icon="PLAY")


def draw_repair(layout, settings):
    draw_settings(layout, settings, REPAIR)
    row = layout.row(align=True)
    row.operator("breakbricks.apply_repair")
    row.operator("breakbricks.check_rest")


def draw_result(layout, context, settings):
    if settings.result:
        layout.label(text=settings.result)
    row = layout.row(align=True)
    row.operator("breakbricks.lock")
    row.operator("breakbricks.unlock")
    active = context.active_object
    if active is not None and active.get(bake.LOCKED):
        layout.label(text=f"{active.name} is locked", icon="LOCKED")
    layout.operator("breakbricks.restore")


# -- the sections of the panel --------------------------------------------------------------------------------------
def _model(box, empty, settings):
    draw_prepare(box, empty, settings)
    if settings.summary:
        draw_loose(box, settings)
        draw_by_hand(box, empty)


def _groups(box, context, empty, settings):
    box.label(text="Groups", icon="OUTLINER_COLLECTION")
    draw_groups(box, settings)


def _controls(box, context, empty, settings):
    box.label(text="Control Objects", icon="SPHERE")
    found = draw_control(box, context, settings)
    if found:
        draw_control_behaviour(*found)
    draw_settings(box, settings, FRAGMENTS)
    draw_preview(box, settings)


def _colliders(box, context, empty, settings):
    box.label(text="Colliders", icon="MOD_PHYSICS")
    box.prop(settings, "floor")
    _list(box, "BREAKBRICKS_UL_colliders", settings, "colliders", "collider_index", "collider")


def _simulate(box, context, empty, settings):
    box.label(text="Simulate", icon="PHYSICS")
    draw_settings(box, settings, SIMULATE)
    draw_simulate(box)


def _repair(box, context, empty, settings):
    box.label(text="Repair", icon="MODIFIER")
    draw_repair(box, settings)


def _result(box, context, empty, settings):
    box.label(text="Result", icon="KEYFRAME_HLT")
    draw_result(box, context, settings)


CLASSES = (BREAKBRICKS_UL_groups, BREAKBRICKS_UL_colliders, BREAKBRICKS_PT_main)
