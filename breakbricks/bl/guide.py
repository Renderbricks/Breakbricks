"""The Start Guide: eight steps through the add-on, in place of the panel. A step says in two or three points what to do,
draws exactly the controls it speaks of - with the pieces of panel.py -, reads from the scene whether it is done, and
proposes something to try.

Its state is kept in this module, as job.State is: in the scene, undo would throw the guide back to an earlier step and
a saved file would open in the middle of it."""
import json
from dataclasses import dataclass

import bpy
from bpy.props import IntProperty

from ..bbcore.constants import FORMAT
from . import job, panel, scene, typeset

RELEASES = "https://github.com/Renderbricks/Breakbricks/releases"
DOCS = "https://github.com/Renderbricks/Breakbricks#documentation"
ISSUES = "https://github.com/Renderbricks/Breakbricks/issues"
DISCORD = "https://discord.gg/z9QqqZhBTZ"
CHANGES = ("fragment_size", "fragment_seed", "impact", "scale_feel")


class State:
    active = False
    step = 0


@dataclass(frozen=True)
class Step:
    title: str
    draw: object                # (layout, context, empty): the controls the points name
    state: object               # (context, empty) -> (done, line)
    points: tuple
    attempt: str                # shown after "Try:"
    without: tuple = ()         # the points while there is no model


# -- the controls of the steps ----------------------------------------------------------------------------------------
def links(layout, *entries):
    row = layout.row(align=True)
    for text, icon, url in entries:
        row.operator("wm.url_open", text=text, icon=icon).url = url


def _draw_prepare(layout, context, empty):
    if empty is not None:
        panel.draw_prepare(layout, empty, empty.breakbricks)
        return
    panel.draw_no_model(layout, context)
    links(layout, ("Pet Shop Model", "URL", RELEASES), ("Documentation", "HELP", DOCS))


def _draw_ball(layout, context, empty):
    found = panel.draw_control(layout, context, empty.breakbricks)
    if found:
        column, ball = found
        column.prop(ball, "location")
    column = layout.column(align=True)
    column.prop(context.scene.render, "fps", text="Frame Rate")
    column.prop(context.scene, "frame_start", text="Start")
    column.prop(context.scene, "frame_end", text="End")


def _draw_preview(layout, context, empty):
    panel.draw_preview(layout, empty.breakbricks)


def _draw_simulate(layout, context, empty):
    panel.draw_simulate(layout)


def _draw_change(layout, context, empty):
    settings = empty.breakbricks
    panel.draw_settings(layout, settings, panel.FRAGMENTS)
    panel.draw_preview(layout, settings, select=False)
    panel.draw_settings(layout, settings, ("impact", "scale_feel"))
    panel.draw_simulate(layout)


def _draw_groups(layout, context, empty):
    panel.draw_groups(layout, empty.breakbricks)
    panel.draw_simulate(layout)


def _draw_calm(layout, context, empty):
    panel.draw_repair(layout, empty.breakbricks)


def _draw_keep(layout, context, empty):
    panel.draw_result(layout, context, empty.breakbricks)
    box = layout.box()
    typeset.justified_bullets(box, (FEEDBACK,), context, prefix="")
    links(box, ("Documentation", "HELP", DOCS), ("Discord", "URL", DISCORD), ("GitHub", "URL", ISSUES))


# -- what is done -----------------------------------------------------------------------------------------------------
# Read on every redraw: only the settings, the lists and the control objects, never the parts.
def changed(settings, names):
    """The names, as the panel shows them, of the settings that are not at their default"""
    known = settings.bl_rna.properties
    return [known[name].name for name in names if abs(getattr(settings, name) - known[name].default) > 1e-6]


def _prepared(context, empty):
    if empty is None:
        return False, "No model selected yet"
    if not bpy.data.filepath:
        return False, "The .blend file is not saved yet"
    if not empty.breakbricks.summary:
        return False, "Not prepared yet"
    if json.loads(empty.breakbricks.summary).get("format") != FORMAT:
        return False, "Prepared by an older Breakbricks"
    return True, "The model is prepared"


def _moves(ob):
    """Animated itself, or carried by something that is"""
    while ob is not None:
        if scene.animated(ob):
            return True
        ob = ob.parent
    return False


def _animated(context, empty):
    controls = empty.breakbricks.controls
    if controls is None or not controls.all_objects:
        return False, "No control object yet"
    if not any(_moves(ob) for ob in controls.all_objects):
        return False, "The control object is not animated yet"
    return True, "The control object is animated"


def _previewed(context, empty):
    found = json.loads(empty.breakbricks.preview or "{}")
    if "pieces" not in found:
        return False, "No preview yet"
    if not found["released"]:
        return False, "Nothing comes off yet"
    return True, f"{found['released']} parts come off in {found['pieces']} pieces"


def _simulated(context, empty):
    result = empty.breakbricks.result
    return bool(result), result.split(",")[0] or "Not simulated yet"


def _tuned(names, missing):
    def state(context, empty):
        settings = empty.breakbricks
        if not settings.result:
            return False, missing
        found = changed(settings, names)
        return bool(found), "Changed: " + ", ".join(found) if found else "These settings are at their defaults"
    return state


def _grouped(context, empty):
    groups = [entry for entry in empty.breakbricks.groups if entry.collection]
    if not groups:
        return False, "No group yet"
    holding = sum(entry.behaviour == "HOLD" for entry in groups)
    return True, f"Groups: {len(groups)}, holding: {holding}, anchored: {sum(entry.anchored for entry in groups)}"


def _kept(context, empty):
    return True, ("The result is on your parts as keyframes" if empty.breakbricks.result
                  else "No result at the moment")


# -- the steps --------------------------------------------------------------------------------------------------------
# Texts changed? Then run tools/hyphenate_guide.py. What a text names in the panel's words is drawn in its step, and
# the other way round (tests/blender/test_guide.py).
STEPS = (
    Step("Prepare the model", _draw_prepare, _prepared, (
        "Breakbricks first finds out which part hangs on which, from the real connection points of the parts: studs, "
        "pins, axles and clips.",
        "Save the .blend file, click any part of the model and press Prepare. For a Mecabricks model, File names its .zmbx; "
        "after an import from this panel it is filled in. An LDraw model needs no file.",
        "Prepare runs once per model and can take a while for a large one. What it finds is kept in a folder "
        "breakbricks beside the .blend file."),
        "Read the lines that appear below the button: how many parts and connections were found. A few parts without a known "
        "connection are normal, they hang on whatever they touch.",
        ("Import from Mecabricks starts the Mecabricks add-on and then offers to save the .blend file. Import an LDraw model "
         "under File, Import, with one object per part. Then click any part of it.",
         "No model at hand? Open Practice Model saves a small spaceship where you like and opens it. Click any part of the "
         "ship to go on.",
         "Pet Shop Model leads to a larger one for download. Documentation has the quick start, a tutorial with three models "
         "and every button and setting.")),
    Step("Animate a ball", _draw_ball, _animated, (
        "Add Control Object puts a ball at the 3D cursor. Whatever the ball touches on its way comes off the model.",
        "Animate it like any object: go to frame 10, put it beside the model with Location and press I over the 3D view. Go to "
        "frame 50, put it on the other side and press I again.",
        "Size is its reach. Shape can be Sphere or Cube, other shapes do nothing. Frame Rate, Start and End are those of the "
        "scene; fewer frames between the two keys make a faster ball."),
        "Play the timeline. The ball should pass right through the model. Nothing breaks yet: that comes in step 4."),
    Step("Preview the breaks", _draw_preview, _previewed, (
        "Preview Breaks works out which connections open in which frame, without simulating.",
        "The lines below it say how many parts come off in how many pieces and how many are held. A warning counts parts "
        "that would fall from the first frame on.",
        "Select Released selects the parts that are already free at the current frame. Once the ball is through, that is all "
        "of them, whichever frame you choose."),
        "Go to the frame where the ball has just entered the model and press Select Released: only a few parts light up. Go on "
        "five frames and press it again: now there are more."),
    Step("Simulate", _draw_simulate, _simulated, (
        "Simulate lets the released parts fall and writes the result as keyframes onto your parts. Esc cancels and "
        "leaves your parts as they were.",
        "It runs from the first to the last frame of the scene. The debris needs time after the hit: with the ball gone at "
        "frame 50, let the scene end at 100 or later.",
        "Play the timeline when it is done. From here on the file plays and renders without the add-on."),
        "Look at the last frame. If parts are still in the air or rolling there, the scene ends too early: give End in step 2 "
        "50 frames more and press Simulate again."),
    Step("Change the break", _draw_change, _tuned(CHANGES, "Simulate once first (step 4)"), (
        "Fragment size is how many parts stay together where the ball hits, on average. Another Seed breaks the model "
        "differently. Preview Breaks shows the new number of pieces without simulating.",
        "Breaks on impact is how easily chunks break again when they land or are hit. At 0 % they stay whole in the fall; the "
        "ball still breaks the model as before.",
        "Scale feel 1 falls like the toy on a table. Higher values fall slower, like something that many times as big. "
        "Press Simulate to see either."),
        "Set Fragment size to 1 and simulate: every part that is hit comes off alone. Then take 12 and Breaks on impact "
        "at 80 %."),
    Step("Groups and anchors", _draw_groups, _grouped, (
        "A group is a collection of parts that behaves in its own way. Select parts and press Selection to New Group, or "
        "select one part and press + to list its collection.",
        "In the list, Breaks by control is the usual behaviour. Holds keeps the group in one piece; it can still fall as "
        "a whole. The pin makes its parts stand fixed in space.",
        "Anchor says what else stands fixed: Lowest parts, the ones the model stands on, or None."),
        "Select a roof, a tower or a wing, make it a group and set it to Holds. Press Simulate: what holds comes down in "
        "one piece."),
    Step("Calm the result", _draw_calm, _tuned(panel.REPAIR, "Nothing to calm yet: simulate first (step 4)"), (
        "Trembling and slow sliding are taken out after the simulation. Change a value and press Apply: it starts from "
        "the raw simulation every time and does not simulate again.",
        "Smooth flicker takes out jerking from one frame to the next. Standing still freezes parts that hardly leave their "
        "place, Rest says how slow counts as lying still, After-slide is how much of the last slow sliding is kept.",
        "Check Last Frame lets the last frame run on for a second and selects the parts that would still fall."),
        "All this is about millimetres, so go close to the debris. Switch Smooth flicker off, press Apply and play the "
        "timeline. Then switch it on and press Apply again: the jerking is gone."),
    Step("Keep it or start over", _draw_keep, _kept, (
        "The result is ordinary keyframes on your own parts. Edit any of them by hand: Breakbricks notices it and leaves "
        "that part alone from then on.",
        "Lock Selected keeps the selected parts as they are now, whatever is simulated later. Unlock gives them back to "
        "the simulation.",
        "Restore Original takes the keyframes off again and puts the model back as it was before the first simulation."),
        "Lock a chunk whose fall you like, go back to step 5, change the Seed and simulate: everything else falls anew, "
        "the locked parts keep their keyframes."),
)
FEEDBACK = ("Breakbricks is being tested, and your view helps. Three questions: Are the chunks the right size? Do they fall "
            "with the right weight and speed? What did you miss? Answer on Discord or as an issue on GitHub. Documentation "
            "explains every button and setting.")


def texts():
    """Every text of the guide"""
    return [text for step in STEPS for text in (step.title, *step.points, step.attempt, *step.without)] + [FEEDBACK]


def draw(layout, context):
    """The guide, where the panel would be"""
    number = min(State.step, len(STEPS) - 1)
    step, empty = STEPS[number], scene.active_model(context)
    head = layout.row()
    head.label(text=f"Step {number + 1} of {len(STEPS)}: {step.title}")
    head.operator("breakbricks.guide_exit", text="", icon="X")
    without = empty is None and bool(step.without)
    typeset.justified_bullets(layout.box(), step.without if without else step.points, context)
    body = layout.column()
    body.enabled = not job.State.running
    if number and (empty is None or not empty.breakbricks.summary):
        done, line = False, "No prepared model: go back to step 1"
    else:
        step.draw(body, context, empty)
        done, line = step.state(context, empty)
    typeset.status(layout, done, line)
    if not without:
        typeset.justified_bullets(layout.box(), (step.attempt,), context, prefix="Try:  ")
    row = layout.row(align=True)
    row.enabled = not job.State.running
    if number:
        row.operator("breakbricks.guide_nav", text="Back", icon="TRIA_LEFT").delta = -1
    if number < len(STEPS) - 1:
        row.operator("breakbricks.guide_nav", text="Next", icon="TRIA_RIGHT", depress=done).delta = 1
    else:
        row.operator("breakbricks.guide_exit", text="Finish", icon="CHECKMARK", depress=True)


# -- navigation -------------------------------------------------------------------------------------------------------
class BREAKBRICKS_OT_guide_start(bpy.types.Operator):
    """Eight steps through Breakbricks, each with an explanation, its controls and something to try"""
    bl_idname = "breakbricks.guide_start"
    bl_label = "Start Guide"
    bl_options = {"REGISTER"}

    def execute(self, context):
        State.active, State.step = True, 0
        job.redraw()
        return {"FINISHED"}


class BREAKBRICKS_OT_guide_nav(bpy.types.Operator):
    """Go to the previous or the next step"""
    bl_idname = "breakbricks.guide_nav"
    bl_label = "Guide Step"
    bl_options = {"INTERNAL"}
    delta: IntProperty(default=1)

    def execute(self, context):
        State.step = max(0, min(State.step + self.delta, len(STEPS) - 1))
        job.redraw()
        return {"FINISHED"}


class BREAKBRICKS_OT_guide_exit(bpy.types.Operator):
    """Close the guide and show the whole panel"""
    bl_idname = "breakbricks.guide_exit"
    bl_label = "Exit Guide"
    bl_options = {"INTERNAL"}

    def execute(self, context):
        State.active = False
        job.redraw()
        return {"FINISHED"}


CLASSES = (BREAKBRICKS_OT_guide_start, BREAKBRICKS_OT_guide_nav, BREAKBRICKS_OT_guide_exit)
