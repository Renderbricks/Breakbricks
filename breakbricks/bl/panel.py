"""The panel in the 3D view's sidebar: seven steps from top to bottom."""
import json

import bpy

from .. import VERSION
from ..bbcore.constants import FORMAT
from . import bake, scene
from .job import State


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
        if State.running:
            self.layout.progress(factor=State.share, text=f"{State.title}: {State.text}")
            self.layout.label(text="Almost done" if State.no_return else "Esc cancels")
        empty = scene.active_model(context)
        if empty is None:
            for k, line in enumerate(scene.why_not(context)):
                self.layout.label(text=line, icon="BLANK1" if k else "INFO")
            if sum(ob.type == "EMPTY" and bool(ob.breakbricks.folder) for ob in context.scene.objects) > 1:
                self.layout.label(text="For an obstacle: a part first, then the obstacle")
            return
        layout = self.layout.column()
        layout.enabled = not State.running
        settings = empty.breakbricks
        _model(layout.box(), empty, settings)
        if settings.summary:
            for draw in (_groups, _controls, _colliders, _simulate, _repair, _result):
                draw(layout.box(), context, empty, settings)


def moved_line(found):
    """What Prepare says about parts that do not stand where the .zmbx file has them, "" if there are none"""
    many = found.get("moved", 0)
    return f"{many} part{'s' if many > 1 else ''} stood elsewhere than in the file" if many else ""


def _model(box, empty, settings):
    box.label(text=f"Model: {empty.name}", icon="OUTLINER_OB_EMPTY")
    if not bpy.data.filepath:
        box.label(text="Save the .blend file first", icon="ERROR")
    ldraw = scene.kind_of(empty) == "ldraw"
    if ldraw:
        box.label(text="LDraw model: its parts are read from the scene")
    else:
        box.prop(settings, "zmbx_path")
    box.operator("breakbricks.prepare")
    if not settings.summary:
        return
    found = json.loads(settings.summary)
    column = box.column(align=True)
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
    box.prop(settings, "auto_fasten")
    box.operator("breakbricks.select_loose")
    column = box.column(align=True)
    column.label(text="Connections of the selection")
    row = column.row(align=True)
    row.operator("breakbricks.fasten")
    row.operator("breakbricks.cut")
    row = column.row(align=True)
    row.operator("breakbricks.release_at_frame")
    row.operator("breakbricks.keep")
    by_hand = sum(len(json.loads(empty.get(name) or "[]")) for name in ("bb_break", "bb_fastened"))
    row = box.row(align=True)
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


def _groups(box, context, empty, settings):
    box.label(text="Groups", icon="OUTLINER_COLLECTION")
    _list(box, "BREAKBRICKS_UL_groups", settings, "groups", "group_index", "group", moves=True)
    box.operator("breakbricks.group_from_selection")
    box.prop(settings, "anchor_mode")


def _controls(box, context, empty, settings):
    box.label(text="Control Objects", icon="SPHERE")
    box.operator("breakbricks.control_add", icon="ADD")
    active = context.active_object
    if active is not None and settings.controls and active.name in settings.controls.all_objects:
        own = active.breakbricks_control
        column = box.column(align=True)
        if active.type == "EMPTY":
            column.prop(active, "empty_display_type", text="Shape")
            column.prop(active, "empty_display_size", text="Size")
        if active.type != "EMPTY" or active.empty_display_type not in ("SPHERE", "CUBE"):
            column.label(text="Only Empties as Sphere or Cube work", icon="ERROR")
        column.prop(own, "push")
        row = column.row()
        row.enabled = own.push
        row.prop(own, "strength")
        column.prop(own, "delay")
        row = column.column(align=True)
        row.enabled = not own.push
        row.prop(own, "spread")
        row.prop(own, "seed")
    column = box.column(align=True)
    column.prop(settings, "fragment_size")
    column.prop(settings, "fragment_seed")
    box.operator("breakbricks.preview")
    found = json.loads(settings.preview or "{}")
    if "pieces" in found:                                       # else: none, or one by an older version
        column = box.column(align=True)
        column.label(text=f"{found['opens']} connections open, frames {found['first']} to {found['last']}"
                     if found["opens"] else "No connection opens")
        column.label(text=f"{found['released']} parts come off in {found['pieces']} pieces, {found['anchored']} are held")
        if found["falls"]:
            column.label(text=f"{found['falls']} parts fall from the first frame", icon="ERROR")
        if found["several"]:
            column.label(text=f"{found['several']} parts are in several groups")
        box.operator("breakbricks.select_released")


def _colliders(box, context, empty, settings):
    box.label(text="Colliders", icon="MOD_PHYSICS")
    box.prop(settings, "floor")
    _list(box, "BREAKBRICKS_UL_colliders", settings, "colliders", "collider_index", "collider")


def _simulate(box, context, empty, settings):
    box.label(text="Simulate", icon="PHYSICS")
    column = box.column(align=True)
    column.prop(settings, "substeps")
    column.prop(settings, "scale_feel")
    column.prop(settings, "friction")
    column.prop(settings, "hold_n")
    column.prop(settings, "impact", slider=True)
    box.operator("breakbricks.simulate", icon="PLAY")


def _repair(box, context, empty, settings):
    box.label(text="Repair", icon="MODIFIER")
    column = box.column(align=True)
    column.prop(settings, "smooth")
    column.prop(settings, "still_mm")
    column.prop(settings, "rest_mm")
    column.prop(settings, "slide", slider=True)
    row = box.row(align=True)
    row.operator("breakbricks.apply_repair")
    row.operator("breakbricks.check_rest")


def _result(box, context, empty, settings):
    box.label(text="Result", icon="KEYFRAME_HLT")
    if settings.result:
        box.label(text=settings.result)
    row = box.row(align=True)
    row.operator("breakbricks.lock")
    row.operator("breakbricks.unlock")
    active = context.active_object
    if active is not None and active.get(bake.LOCKED):
        box.label(text=f"{active.name} is locked", icon="LOCKED")
    box.operator("breakbricks.restore")


CLASSES = (BREAKBRICKS_UL_groups, BREAKBRICKS_UL_colliders, BREAKBRICKS_PT_main)
