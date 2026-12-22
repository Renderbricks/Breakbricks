"""Lists, control objects and work by hand."""
import json

import bpy
from bpy.props import BoolProperty

from . import bake, pipeline, scene
from .job import State, UserError
from .simulate_op import NeedsModel, select


class ModelOperator:
    """Short operators on the active model"""
    @classmethod
    def poll(cls, context):
        if scene.active_model(context) is None:
            cls.poll_message_set(". ".join(scene.why_not(context)))
            return False
        if State.running:
            cls.poll_message_set("Breakbricks is busy")
            return False
        return True


class PartOperator(NeedsModel):
    """Short operators on parts of a prepared model"""
    @classmethod
    def poll(cls, context):
        return cls.allowed(context)

    def selected(self, context):
        """(Empty, selected parts of the model)"""
        empty = scene.active_model(context)
        parts = [ob for ob in context.selected_objects if scene.ORDINAL in ob and scene.belongs(ob, empty)]
        if not parts:
            self.report({"ERROR"}, "Select parts of the model")
        return empty, parts


# -- collection lists -----------------------------------------------------------------------------------------------
class _ListAdd(ModelOperator):
    """"+" adds the collection of the selected object"""
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        empty, ob = scene.active_model(context), context.active_object
        entries = getattr(empty.breakbricks, self.list)
        found = ob.users_collection[0] if ob is not None and ob.users_collection else None
        if found is None or found == context.scene.collection:
            self.report({"ERROR"}, "Select an object that is in a collection of its own")
            return {"CANCELLED"}
        if any(entry.collection == found for entry in entries):
            self.report({"ERROR"}, f"{found.name} is in the list already")
            return {"CANCELLED"}
        entries.add().collection = found
        setattr(empty.breakbricks, self.index, len(entries) - 1)
        return {"FINISHED"}


class _ListRemove(ModelOperator):
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        settings = scene.active_model(context).breakbricks
        entries, at = getattr(settings, self.list), getattr(settings, self.index)
        if not 0 <= at < len(entries):
            return {"CANCELLED"}
        entries.remove(at)
        setattr(settings, self.index, max(0, min(at, len(entries) - 1)))
        return {"FINISHED"}


class BREAKBRICKS_OT_group_add(_ListAdd, bpy.types.Operator):
    """Add the collection of the selected object"""
    bl_idname = "breakbricks.group_add"
    bl_label = "Add Group"
    list, index = "groups", "group_index"


class BREAKBRICKS_OT_group_remove(_ListRemove, bpy.types.Operator):
    """Take the collection off the list; the collection itself stays"""
    bl_idname = "breakbricks.group_remove"
    bl_label = "Remove Group"
    list, index = "groups", "group_index"


class BREAKBRICKS_OT_group_move(ModelOperator, bpy.types.Operator):
    """Where a part is in several listed collections side by side, the upper one counts"""
    bl_idname = "breakbricks.group_move"
    bl_label = "Move Group"
    bl_options = {"REGISTER", "UNDO"}
    up: BoolProperty()

    def execute(self, context):
        settings = scene.active_model(context).breakbricks
        to = settings.group_index + (-1 if self.up else 1)
        if not 0 <= to < len(settings.groups):
            return {"CANCELLED"}
        settings.groups.move(settings.group_index, to)
        settings.group_index = to
        return {"FINISHED"}


class BREAKBRICKS_OT_group_from_selection(PartOperator, bpy.types.Operator):
    """Move the selected parts into a new collection and add it to the list"""
    bl_idname = "breakbricks.group_from_selection"
    bl_label = "Selection to New Group"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        empty, parts = self.selected(context)
        if not parts:
            return {"CANCELLED"}
        new = bpy.data.collections.new(f"{empty.name} Group")
        empty.users_collection[0].children.link(new)
        for ob in parts:
            for old in ob.users_collection:
                old.objects.unlink(ob)
            new.objects.link(ob)
        settings = empty.breakbricks
        settings.groups.add().collection = new
        settings.group_index = len(settings.groups) - 1
        return {"FINISHED"}


class BREAKBRICKS_OT_collider_add(_ListAdd, bpy.types.Operator):
    """Add the collection of the selected object: its meshes are obstacles. Switches the built-in floor off"""
    bl_idname = "breakbricks.collider_add"
    bl_label = "Add Colliders"
    list, index = "colliders", "collider_index"

    def execute(self, context):
        if scene.model_of(context.active_object) is not None:
            self.report({"ERROR"}, "Select the obstacle, not the model")
            return {"CANCELLED"}
        done = super().execute(context)
        settings = scene.active_model(context).breakbricks
        if done == {"FINISHED"} and settings.floor:
            settings.floor = False
            self.report({"INFO"}, "The built-in floor is off now: your objects are the floor")
        return done


class BREAKBRICKS_OT_collider_remove(_ListRemove, bpy.types.Operator):
    """Take the collection off the list"""
    bl_idname = "breakbricks.collider_remove"
    bl_label = "Remove Colliders"
    list, index = "colliders", "collider_index"


# -- control objects ------------------------------------------------------------------------------------------------
class BREAKBRICKS_OT_control_add(PartOperator, bpy.types.Operator):
    """Add a ball at the 3D cursor. Animate it through the model: what it touches comes off"""
    bl_idname = "breakbricks.control_add"
    bl_label = "Add Control Object"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        empty = scene.active_model(context)
        settings = empty.breakbricks
        if settings.controls is None:
            settings.controls = bpy.data.collections.new(f"BB Controls {empty.name}")
        if settings.controls not in context.scene.collection.children_recursive:
            context.scene.collection.children.link(settings.controls)
        ob = bpy.data.objects.new("BB_Control", None)
        ob.empty_display_type = "SPHERE"
        # 50 mm of the model, in scene units
        mm = json.loads(settings.summary or "{}").get("mm_per_unit")
        ob.empty_display_size = 50 / mm if mm else 50 * sum(empty.matrix_world.to_scale()) / 3
        ob.location = context.scene.cursor.location
        settings.controls.objects.link(ob)
        select(context, [ob])
        return {"FINISHED"}


# -- by hand --------------------------------------------------------------------------------------------------------
class BREAKBRICKS_OT_select_loose(PartOperator, bpy.types.Operator):
    """Select the parts without a known connection. They hang on the part they touch; check them"""
    bl_idname = "breakbricks.select_loose"
    bl_label = "Select Loose"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        try:
            prepared = scene.load(scene.active_model(context))
        except UserError as error:
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        select(context, [prepared.objects[n] for n in prepared.info["loose"]])
        return {"FINISHED"}


def entries_of(empty, name):
    """bb_fastened: [[i, j]], bb_break: [[i, j, frame | "never" | "start"]]; i < j"""
    return json.loads(empty.get(name) or "[]")


class BREAKBRICKS_OT_fasten(PartOperator, bpy.types.Operator):
    """Hang each selected part on the active one"""
    bl_idname = "breakbricks.fasten"
    bl_label = "Fasten"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        empty, parts = self.selected(context)
        active = context.active_object
        others = [ob for ob in parts if ob != active]
        if active not in parts or not others:
            self.report({"ERROR"}, "Select two or more parts: the others are fastened to the active one")
            return {"CANCELLED"}
        old = {tuple(pair) for pair in entries_of(empty, "bb_fastened")}
        new = {tuple(sorted((int(active[scene.ORDINAL]), int(ob[scene.ORDINAL])))) for ob in others}
        empty["bb_fastened"] = json.dumps(sorted(old | new))
        # a break between the two, set earlier, would undo the fastening
        empty["bb_break"] = json.dumps([e for e in entries_of(empty, "bb_break") if tuple(e[:2]) not in new])
        return {"FINISHED"}


class _Border(PartOperator):
    """Sets the break frame of every connection between selected and other parts"""
    bl_options = {"REGISTER", "UNDO"}
    inside = False                  # also the connections among the selected parts

    def execute(self, context):
        empty, parts = self.selected(context)
        if not parts:
            return {"CANCELLED"}
        try:
            pairs = pipeline.used_net(scene.load(empty)).pairs.tolist()
        except UserError as error:
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        mine = {int(ob[scene.ORDINAL]) for ob in parts}
        border = {tuple(pair) for pair in pairs if (pair[0] in mine) != (pair[1] in mine)
                  or self.inside and pair[0] in mine}
        if not border:
            self.report({"ERROR"}, "The selection is not connected to anything" + ("" if self.inside else " else"))
            return {"CANCELLED"}
        kept = [e for e in entries_of(empty, "bb_break") if tuple(e[:2]) not in border]
        empty["bb_break"] = json.dumps(sorted(kept + [[*pair, self.value(context)] for pair in border],
                                              key=lambda e: e[:2]))
        self.report({"INFO"}, f"{len(border)} connections")
        return {"FINISHED"}


class BREAKBRICKS_OT_cut(_Border, bpy.types.Operator):
    """Separate the selected parts from the rest, from the first frame on"""
    bl_idname = "breakbricks.cut"
    bl_label = "Cut"

    def value(self, context):
        return "start"


class BREAKBRICKS_OT_release_at_frame(_Border, bpy.types.Operator):
    """The selected parts come off at the current frame, as one piece"""
    bl_idname = "breakbricks.release_at_frame"
    bl_label = "Release at Frame"

    def value(self, context):
        return context.scene.frame_current


class BREAKBRICKS_OT_keep(_Border, bpy.types.Operator):
    """The selected parts never come off what they are connected to, whatever touches them"""
    bl_idname = "breakbricks.keep"
    bl_label = "Never Release"
    inside = True

    def value(self, context):
        return "never"


class BREAKBRICKS_OT_clear_overrides(PartOperator, bpy.types.Operator):
    """Forget what was fastened, cut or released by hand at the selected parts"""
    bl_idname = "breakbricks.clear_overrides"
    bl_label = "Clear"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        empty, parts = self.selected(context)
        if not parts:
            return {"CANCELLED"}
        mine = {int(ob[scene.ORDINAL]) for ob in parts}
        for name in ("bb_break", "bb_fastened"):
            empty[name] = json.dumps([e for e in entries_of(empty, name) if not mine & set(e[:2])])
        return {"FINISHED"}


class BREAKBRICKS_OT_lock(PartOperator, bpy.types.Operator):
    """Keep the selected parts as they are now: no simulation changes them any more"""
    bl_idname = "breakbricks.lock"
    bl_label = "Lock Selected"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        _, parts = self.selected(context)
        for ob in parts:
            ob[bake.LOCKED] = True
        return {"FINISHED"} if parts else {"CANCELLED"}


class BREAKBRICKS_OT_unlock(PartOperator, bpy.types.Operator):
    """Give the selected parts back to the simulation: the next one replaces the keyframes Breakbricks wrote. Parts with
    keyframes you made yourself go on moving by them"""
    bl_idname = "breakbricks.unlock"
    bl_label = "Unlock"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        _, parts = self.selected(context)
        for ob in parts:
            if bake.LOCKED in ob:
                del ob[bake.LOCKED]
            if scene.REST in ob and bake.is_hand(ob):   # our keys, edited: they may be replaced again
                ob[bake.MARK] = bake.fingerprint(ob)
        return {"FINISHED"} if parts else {"CANCELLED"}


class BREAKBRICKS_OT_restore(PartOperator, bpy.types.Operator):
    """Put the model back as it was before the first simulation"""
    bl_idname = "breakbricks.restore"
    bl_label = "Restore Original"
    bl_options = {"REGISTER", "UNDO"}
    hand: BoolProperty(name="Locked parts too", description="Also deletes the keyframes of locked and edited parts")

    def execute(self, context):
        count = bake.restore(scene.active_model(context), self.hand)
        self.report({"INFO"}, f"{count} parts are back in their place")
        return {"FINISHED"}


CLASSES = (BREAKBRICKS_OT_group_add, BREAKBRICKS_OT_group_remove, BREAKBRICKS_OT_group_move,
           BREAKBRICKS_OT_group_from_selection, BREAKBRICKS_OT_collider_add, BREAKBRICKS_OT_collider_remove,
           BREAKBRICKS_OT_control_add, BREAKBRICKS_OT_select_loose, BREAKBRICKS_OT_fasten, BREAKBRICKS_OT_cut,
           BREAKBRICKS_OT_release_at_frame, BREAKBRICKS_OT_keep, BREAKBRICKS_OT_clear_overrides, BREAKBRICKS_OT_lock,
           BREAKBRICKS_OT_unlock, BREAKBRICKS_OT_restore)
