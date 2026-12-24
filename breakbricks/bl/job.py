"""Long work without freezing Blender.

An operator that takes long describes its work as a generator: it yields (text, done, of) whenever it can be
interrupted, WAIT in between when there is nothing to do but wait. From the panel the generator is driven by a timer -
the progress shows in the panel and the status bar, Esc cancels -, from a script it simply runs to its end."""
import json
import os
import subprocess
import sys
import time
import traceback

import bpy

WAIT = object()
TICK = 0.1                      # seconds between two looks at the work
BUDGET = 0.06                   # seconds of work per look
# what still reaches the 3D view while a job runs: looking around, nothing that changes the scene
LOOK = {"MIDDLEMOUSE", "WHEELUPMOUSE", "WHEELDOWNMOUSE", "WHEELINMOUSE", "WHEELOUTMOUSE", "TRACKPADPAN",
        "TRACKPADZOOM", "NDOF_MOTION", "MOUSEMOVE", "INBETWEEN_MOUSEMOVE", "TIMER", "TIMER_REGION"}


class UserError(Exception):
    """Something the user can put right; the text is shown"""


class State:
    """What the panel shows while a job runs"""
    running = False
    no_return = False           # the result is being written: too late to cancel
    title = text = ""
    share = 0.0
    work = timer = None         # of the job that runs in the window: stop() needs them


def stop():
    """End the running job from outside: Blender drops the modal operator of a class that is unregistered without
    calling cancel(). A result that is being written is finished at once; else the work is closed, which ends the child"""
    work, timer, State.work, State.timer = State.work, State.timer, None, None
    try:
        if work is not None and State.no_return:
            for step in work:
                if step is WAIT:
                    time.sleep(0.02)
        elif work is not None:
            work.close()
    except Exception:                           # the add-on has to go all the same
        traceback.print_exc()
    if work is not None:
        if timer is not None:
            bpy.context.window_manager.event_timer_remove(timer)
        clear_status()
    State.running = State.no_return = False


def clear_status():
    for workspace in bpy.data.workspaces:
        workspace.status_text_set(None)


def redraw():
    for window in bpy.context.window_manager.windows:
        for area in window.screen.areas:
            if area.type == "VIEW_3D":
                area.tag_redraw()


class JobOperator:
    """Mixin: an operator with work(context) -> generator"""
    title = "Breakbricks"

    @classmethod
    def poll(cls, context):
        if State.running:
            cls.poll_message_set("Breakbricks is busy")
            return False
        return cls.allowed(context)

    @classmethod
    def allowed(cls, context):
        return True

    def execute(self, context):
        State.running, State.no_return = True, False
        try:
            for step in self.work(context):
                if step is WAIT:
                    time.sleep(0.02)
        except UserError as error:
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        finally:
            State.running = False
        return {"FINISHED"}

    def invoke(self, context, event):
        if bpy.app.background:
            return self.execute(context)
        self._work = self.work(context)
        State.running, State.no_return = True, False
        State.title, State.text, State.share = self.title, "Starting", 0.0
        self._timer = context.window_manager.event_timer_add(TICK, window=context.window)
        State.work, State.timer = self._work, self._timer
        context.window_manager.modal_handler_add(self)
        redraw()
        return {"RUNNING_MODAL"}

    def modal(self, context, event):
        if event.type == "ESC" and event.value == "PRESS" and not State.no_return:
            return self._end(context, "Cancelled, nothing was changed")
        if event.type != "TIMER":
            return {"PASS_THROUGH"} if event.type in LOOK else {"RUNNING_MODAL"}
        until = time.monotonic() + BUDGET
        try:
            while time.monotonic() < until:
                step = next(self._work)
                if step is WAIT:
                    break
                State.text, done, of = step
                State.share = done / of if of else 0.0
        except StopIteration:
            self._end(context)
            return {"FINISHED"}
        except UserError as error:
            self.report({"ERROR"}, str(error))
            return self._end(context)
        except Exception:
            self._end(context)
            raise
        context.workspace.status_text_set(f"{self.title}: {State.text}  {State.share:.0%}   Esc cancels")
        redraw()
        return {"PASS_THROUGH"}

    def _end(self, context, message=""):
        State.work = State.timer = None
        self._work.close()                      # runs the generator's finally blocks: child process, current frame
        context.window_manager.event_timer_remove(self._timer)
        context.workspace.status_text_set(None)
        State.running = False
        redraw()
        if message:
            self.report({"INFO"}, message)
        return {"CANCELLED"}

    def cancel(self, context):
        """Blender ends the operator itself, for instance because another file is opened"""
        State.work = State.timer = None
        self._work.close()
        clear_status()
        State.running = False


def child(module, arguments, folder):
    """Generator: run a module of bbcore in a process of its own, report its progress, end it when this generator is
    closed. arguments: file names in folder; progress.json comes last."""
    import numpy
    import rapier3d
    progress, stop = os.path.join(folder, "progress.json"), os.path.join(folder, "cancel")
    for path in (progress, stop):
        if os.path.exists(path):
            os.remove(path)
    addon = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    # Blender's numpy before the folder of rapier3d: other add-ons may have put another numpy beside it
    places = [addon, *(os.path.dirname(os.path.dirname(m.__file__)) for m in (numpy, rapier3d))]
    quiet = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0)
    with open(os.path.join(folder, "log.txt"), "w", encoding="utf-8") as log:
        process = subprocess.Popen([sys.executable, "-s", "-m", "bbcore." + module, *arguments, "progress.json"],
                                   cwd=folder, env=dict(os.environ, PYTHONPATH=os.pathsep.join(dict.fromkeys(places))),
                                   stdin=subprocess.DEVNULL, stdout=log, stderr=log, creationflags=quiet)
        try:
            while process.poll() is None:
                said = _read(progress)
                if said:
                    yield said["message"], said["done"], said["of"]
                yield WAIT
        finally:
            if process.poll() is None:
                with open(stop, "w", encoding="utf-8"):
                    pass
                try:
                    process.wait(2)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
            if os.path.exists(stop):
                os.remove(stop)
    said = _read(progress) or {}
    if process.returncode != 0 or said.get("state") != "done":
        if said.get("state") == "error":
            raise UserError(said["message"])
        raise UserError(f"The calculation stopped unexpectedly (code {process.returncode}), nothing was changed. "
                        f"Details: {os.path.join(folder, 'log.txt')}")


def _read(path):
    try:
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError):
        return None                             # not written yet, or being replaced this moment
