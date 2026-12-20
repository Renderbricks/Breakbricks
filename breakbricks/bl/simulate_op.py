"""Preview, Simulate, repair and what checks them. Every operator here works on the active model."""
import json
import os
from dataclasses import replace

import bpy
import numpy as np

from ..bbcore import poses as P
from ..bbcore import simulate
from ..bbcore.constants import FROM_START, NEVER
from . import bake, job, pipeline, sample, scene

FLOATING_MM = 2.0               # a part that gets this far within a second from rest was not supported


class NeedsModel:
    """Poll of everything that needs a prepared model"""
    @classmethod
    def allowed(cls, context):
        empty = scene.active_model(context)
        if empty is None:
            cls.poll_message_set("Select a part of a Mecabricks model")
        elif not empty.breakbricks.summary:
            cls.poll_message_set("Prepare the model first")
        elif not bpy.data.filepath:
            cls.poll_message_set("Save the .blend file first")
        elif job.State.running:
            cls.poll_message_set("Breakbricks is busy")
        else:
            return True
        return False


def planned(context):
    """Generator that returns everything up to the plan: (prepared, sampled, net, plan, breaks, first, last)"""
    prepared = scene.load(scene.active_model(context))
    first, last = context.scene.frame_start, context.scene.frame_end
    if last <= first:
        raise job.UserError("The scene's frame range is empty")
    sampled = yield from sample.sample(context, prepared, first, last)
    yield "Planning the breaks", 0, 1
    net, frames, held, _until, plan, breaks = pipeline.plan(context, prepared, sampled, first, last)
    opens = (frames != NEVER) & (frames <= last)
    real = np.maximum(frames[opens], first)
    _, several = pipeline.group_of(context, prepared)
    leave = plan.dynamic[-1]
    prepared.empty.breakbricks.preview = json.dumps({
        "opens": int(opens.sum()), "of": len(frames), "first": int(real.min(initial=last)),
        "last": int(real.max(initial=first)), "released": int(plan.dynamic.any(0).sum()),
        "anchored": int(held.sum()), "pieces": len(np.unique(plan.labels[-1][leave])),
        "several": int(several.sum()), "falls": int(plan.dynamic[0].sum())})
    np.savez_compressed(os.path.join(prepared.folder, "plan.npz"), frames=plan.frames, labels=plan.labels,
                        dynamic=plan.dynamic)
    return prepared, sampled, net, plan, breaks, first, last


class BREAKBRICKS_OT_preview(NeedsModel, job.JobOperator, bpy.types.Operator):
    """Work out which connections open in which frame, without simulating"""
    bl_idname = "breakbricks.preview"
    bl_label = "Preview Breaks"
    title = "Preview"

    def work(self, context):
        _, sampled, *_ = yield from planned(context)
        for note in sampled.notes:
            self.report({"WARNING"}, note)


class BREAKBRICKS_OT_simulate(NeedsModel, job.JobOperator, bpy.types.Operator):
    """Let the released parts fall, then repair the result and write it as keyframes onto the parts"""
    bl_idname = "breakbricks.simulate"
    bl_label = "Simulate"
    bl_options = {"REGISTER", "UNDO"}
    title = "Simulate"

    def work(self, context):
        prepared, sampled, net, plan, breaks, first, last = yield from planned(context)
        if not plan.dynamic.any():
            raise job.UserError("Nothing is released: no control object touches a connection, and every part is held")
        joints, impact_n = pipeline.impact(prepared, net)
        setup = replace(pipeline.job(context, prepared, sampled, first, last), joints=joints)
        breaks = replace(breaks, impact_n=impact_n)
        simulate.save_job(os.path.join(prepared.folder, "new_job.npz"), setup, breaks, pipeline.engine_settings())
        yield from job.child("simulate", ["new_job.npz", "new.npz"], prepared.folder)
        job.State.no_return = True
        for new, name in (("new_job.npz", "job.npz"), ("new.npz", "raw.npz")):
            os.replace(os.path.join(prepared.folder, new), os.path.join(prepared.folder, name))
        bake.keep_raw_info(prepared, first)
        report = yield from bake.apply_repair(prepared)
        say(self, report, sampled.notes)


def say(operator, report, notes=()):
    for note in notes:
        operator.report({"WARNING"}, note)
    if report.kept_hand:
        operator.report({"INFO"}, f"{len(report.kept_hand)} parts were edited by hand: kept and locked")
    operator.report({"INFO"}, f"{report.written} parts move")


class BREAKBRICKS_OT_apply_repair(NeedsModel, job.JobOperator, bpy.types.Operator):
    """Calm the result with the settings above. Starts from the raw simulation every time, without simulating again"""
    bl_idname = "breakbricks.apply_repair"
    bl_label = "Apply"
    bl_options = {"REGISTER", "UNDO"}
    title = "Repair"

    def work(self, context):
        say(self, (yield from bake.apply_repair(scene.load(scene.active_model(context)))))


class BREAKBRICKS_OT_check_rest(NeedsModel, job.JobOperator, bpy.types.Operator):
    """Let the last frame go on for a second and select the parts that fall: they were not supported"""
    bl_idname = "breakbricks.check_rest"
    bl_label = "Check Last Frame"
    title = "Check"

    def work(self, context):
        prepared, raw = bake.load_raw(scene.load(scene.active_model(context)))
        try:
            setup, breaks, settings = simulate.load_job(os.path.join(prepared.folder, "job.npz"))
        except (OSError, simulate.Outdated) as error:
            raise job.UserError("There is no simulation yet: press Simulate") from error
        yield "Reading the last frame", 0, 1
        last = poses_at(context, prepared, raw.frame_start + len(raw.poses) - 1)
        check, end = pipeline.rest_check(setup, breaks, raw, last)
        simulate.save_job(os.path.join(prepared.folder, "check_job.npz"), check, end, settings)
        yield from job.child("simulate", ["check_job.npz", "check.npz"], prepared.folder)
        after = simulate.load_raw(os.path.join(prepared.folder, "check.npz")).poses
        way = np.linalg.norm(after[-1, :, :3] - after[0, :, :3], axis=1)
        way += P.angle(after[-1, :, 3:], after[0, :, 3:]) * prepared.shapes.radius
        found = np.flatnonzero(way > FLOATING_MM)
        select(context, [prepared.objects[n] for n in found])
        self.report({"INFO"}, f"{len(found)} parts would still move" if len(found) else "Everything lies firmly")


def poses_at(context, prepared, frame):
    """(n, 7) relative to rest, as the parts are keyed in this frame. prepared: as load_raw gives it"""
    now = context.scene.frame_current
    context.scene.frame_set(frame)
    graph = context.evaluated_depsgraph_get()
    world = np.array([ob.evaluated_get(graph).matrix_world for ob in prepared.objects])
    context.scene.frame_set(now)
    then = prepared.empty_world @ np.linalg.solve(np.array(prepared.empty.matrix_world), world)
    turn = then @ np.linalg.inv(prepared.rest_world)
    turn[:, :3, 3] *= prepared.mm
    out = np.concatenate([P.from_matrices(m[None]) for m in sample.split_rigid(turn)])
    out[:, :3] += P.rotate(out[:, 3:], bake.rest_pose(prepared, float)[:, :3])
    return out


def select(context, objects):
    for ob in context.selected_objects:
        ob.select_set(False)
    for ob in objects:
        if context.view_layer.objects.get(ob.name) == ob:
            ob.select_set(True)
    if objects:
        context.view_layer.objects.active = objects[0]


class BREAKBRICKS_OT_select_released(NeedsModel, bpy.types.Operator):
    """Select the parts that are free at the current frame, as the last preview has it"""
    bl_idname = "breakbricks.select_released"
    bl_label = "Select Released"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return cls.allowed(context)

    def execute(self, context):
        try:
            prepared = scene.load(scene.active_model(context))
            with np.load(os.path.join(prepared.folder, "plan.npz")) as data:
                frames, dynamic = data["frames"], data["dynamic"]
        except job.UserError as error:
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        except OSError:
            self.report({"ERROR"}, "Press Preview Breaks first")
            return {"CANCELLED"}
        row = max(0, int(np.searchsorted(frames, context.scene.frame_current, "right")) - 1)
        select(context, [prepared.objects[n] for n in np.flatnonzero(dynamic[row])])
        return {"FINISHED"}


CLASSES = (BREAKBRICKS_OT_preview, BREAKBRICKS_OT_simulate, BREAKBRICKS_OT_apply_repair, BREAKBRICKS_OT_check_rest,
           BREAKBRICKS_OT_select_released)
