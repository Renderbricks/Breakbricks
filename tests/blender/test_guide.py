"""The Start Guide: its typesetting, its navigation, and that every step draws what it speaks of and nothing else."""
import json
import re
from types import SimpleNamespace

import bpy
import layout_trace
import pytest
from test_panel_snapshot import PREVIEW, rich

import breakbricks
from breakbricks.bl import bake, guide, hyphens, scene, typeset
from breakbricks.bl.simulate_op import select

FILLS = [(0.5, "\u2009"), (0.25, "\u200a")]
CONTROLS = {                    # step: (operators, settings)
    1: (["prepare"], ["zmbx_path"]),
    2: (["control_add"], ["empty_display_type", "empty_display_size", "location", "fps", "frame_start",
                         "frame_end"]),
    3: (["preview", "select_released"], []),
    4: (["simulate"], []),
    5: (["preview", "simulate"], ["fragment_size", "fragment_seed", "impact", "scale_feel"]),
    6: (["group_add", "group_remove", "group_move", "group_move", "group_from_selection", "simulate"], ["anchor_mode"]),
    7: (["apply_repair", "check_rest"], ["smooth", "still_mm", "rest_mm", "slide"]),
    8: (["lock", "unlock", "restore", "wm.url_open", "wm.url_open", "wm.url_open"], [])}


@pytest.fixture(autouse=True)
def closed():
    yield
    guide.State.active, guide.State.step = False, 0


def wide(text):
    """A font in which every letter is one wide"""
    return sum({"\u2009": 0.5, "\u200a": 0.25, "\u2005": 0.75}.get(c, 1.0) for c in text)


def at(number):
    """The guide's calls at a step, from 1"""
    guide.State.active, guide.State.step = True, number - 1
    return layout_trace.trace(guide.draw, bpy.context)


def body(entries):
    return [e for e in entries if not (e[1] == "operator" and e[2][0].startswith("breakbricks.guide_"))]


def following(entries):
    return next(e for e in entries if e[1] == "operator" and e[3].get("text") == "Next")


# -- typesetting ------------------------------------------------------------------------------------------------------
def test_a_block_fills_every_line_but_the_last():
    text = "Whatever the ball touches on its way comes off the model and falls onto the floor below it"
    lines = typeset.set_block(text, wide, 30, FILLS)
    assert len(lines) > 2 and all(30 - 0.25 < wide(line) <= 30 for line in lines[:-1])
    assert not set(lines[-1]) & {"\u2009", "\u200a"}
    assert " ".join(re.sub("[\u2009\u200a]", "", line) for line in lines) == text


def test_a_long_word_breaks_at_its_points():
    lines = typeset.set_block("every con|nec|tion opens", wide, 11, [])
    assert lines[0].endswith("con-") and lines[1].startswith("nection")
    assert typeset.set_block("a extraordinarily b", wide, 6, []) == ["a", "extraordinarily", "b"]


def test_lines_after_the_first_are_indented_by_the_prefix():
    first, *rest = typeset.set_block("play the timeline and look at it again", wide, 24, FILLS, "Try:  ")
    assert first.startswith("Try:  play") and rest and all(line.startswith(" " * 6 + line.strip()[0]) for line in rest)


def test_the_typesetting_needs_no_window():
    found = layout_trace.trace(typeset.justified_bullets, ("One point", "Another point"), bpy.context)
    assert len(layout_trace.labels(found)) >= 2


def test_every_long_word_of_the_guide_has_its_points():
    words = {word for text in guide.texts() for word in re.findall(rf"[A-Za-z]{{{hyphens.MIN_WORD},}}", text)}
    assert words == set(hyphens.TABLE), "run tools/hyphenate_guide.py"
    assert all(points.replace("|", "") == word for word, points in hyphens.TABLE.items())


# -- frame and navigation ---------------------------------------------------------------------------------------------
def test_start_next_back_and_exit():
    bpy.ops.breakbricks.guide_start()
    assert guide.State.active and guide.State.step == 0
    for _ in range(9):
        bpy.ops.breakbricks.guide_nav(delta=1)
    assert guide.State.step == 7
    for _ in range(9):
        bpy.ops.breakbricks.guide_nav(delta=-1)
    assert guide.State.step == 0
    bpy.ops.breakbricks.guide_nav(delta=1)
    bpy.ops.breakbricks.guide_exit()
    assert not guide.State.active
    bpy.ops.breakbricks.guide_start()
    assert guide.State.step == 0


def test_the_guide_state_is_no_scene_data():
    assert not any("UNDO" in cls.bl_options for cls in guide.CLASSES)
    for kind in (bpy.types.Scene, bpy.types.WindowManager, bpy.types.Object):
        assert not [name for name in kind.bl_rna.properties.keys() if "guide" in name]
    guide.State.active = True
    breakbricks.unregister()
    breakbricks.register()
    assert not guide.State.active


def test_the_guide_stands_in_for_the_panel(case):
    bpy.ops.breakbricks.guide_start()
    labels = layout_trace.labels(layout_trace.panel_trace())
    assert "Step 1 of 8: Prepare the model" in labels and "Groups" not in labels
    bpy.ops.breakbricks.guide_exit()
    assert "Groups" in layout_trace.labels(layout_trace.panel_trace())


def test_the_panel_offers_the_guide_first(case):
    assert layout_trace.panel_trace()[0][2] == ["breakbricks.guide_start"]
    bpy.ops.wm.read_homefile(use_empty=True)
    assert layout_trace.panel_trace()[0][2] == ["breakbricks.guide_start"]


# -- the steps --------------------------------------------------------------------------------------------------------
@pytest.fixture
def full(case):
    rich(case)
    case.settings.result = "149 parts move, 6 gave way under pressure, 8 connections opened on impact, 0 locked"
    return case


def test_every_step_draws_exactly_its_controls(full):
    for number, (operators, fields) in CONTROLS.items():
        found = body(at(number))
        assert (layout_trace.operators(found), layout_trace.fields(found)) == (operators, fields), number


def test_every_step_names_what_it_draws(full):
    active = bpy.context.active_object
    owners = {"BreakbricksModel": full.settings, "BreakbricksControl": active.breakbricks_control, "Object": active,
              "Scene": bpy.context.scene, "RenderSettings": bpy.context.scene.render}
    for number, step in enumerate(guide.STEPS, 1):
        said = " ".join((*step.points, step.attempt, guide.FEEDBACK if number == 8 else ""))
        for entry in body(at(number)):
            if entry[1] == "operator":
                group, name = entry[2][0].split(".")
                text = entry[3].get("text", getattr(bpy.types, f"{group.upper()}_OT_{name}").bl_label)
            elif entry[1] == "prop":
                text = entry[3].get("text", owners[entry[2][0]].bl_rna.properties[entry[2][1]].name)
            else:
                continue
            assert text in said, (number, text)


def test_step_1_works_without_a_model():
    bpy.ops.wm.read_homefile(use_empty=True)
    found = at(1)
    buttons = [e for e in body(found) if e[1] == "operator"]
    shop = [url for _, url in guide.panel.start.MECABRICKS_SHOP]
    assert [e[4].get("url", e[2][0]) for e in buttons] == [
        "breakbricks.import_mecabricks", *shop, "breakbricks.practice_open", guide.RELEASES, guide.DOCS]
    said = " ".join(guide.STEPS[0].without)
    names = [getattr(bpy.types, "BREAKBRICKS_OT_" + e[2][0].split(".")[1]).bl_label for e in (buttons[0], buttons[4])]
    assert all(name in said for name in (*names, *(e[3]["text"] for e in buttons[5:])))
    assert "No model selected yet" in layout_trace.labels(found) and not following(found)[3]["depress"]
    assert not [text for text in layout_trace.labels(found) if text.startswith("Try:")]
    for number in range(2, 9):
        assert "No prepared model: go back to step 1" in layout_trace.labels(at(number))


def test_a_step_is_done_when_its_work_is_done(raw):
    assert guide.STEPS[0].state(bpy.context, raw.empty) == (False, "Not prepared yet")


def test_next_is_highlighted_when_the_step_is_done(case):
    settings = case.settings

    def state(number):
        return guide.STEPS[number - 1].state(bpy.context, case.empty)
    assert state(1)[0] and following(at(1))[3]["depress"]
    assert state(2) == (False, "No control object yet")
    bpy.ops.breakbricks.control_add()
    ball = bpy.context.active_object
    assert state(2) == (False, "The control object is not animated yet") and not following(at(2))[3]["depress"]
    for frame in (1, 20):
        ball.keyframe_insert("location", frame=frame)
    assert state(2)[0] and following(at(2))[3]["depress"]
    ball.animation_data_clear()                                                 # carried by an animated object, as the docs advise
    carrier = bpy.data.objects.new("Carrier", None)
    ball.parent = carrier
    assert not state(2)[0]
    carrier.keyframe_insert("location", frame=1)
    assert state(2) == (True, "The control object is animated")
    settings.preview = json.dumps({"opens": 3, "released": 4})                  # as 0.1.0 wrote it
    assert state(3) == (False, "No preview yet")
    settings.preview = json.dumps({**PREVIEW, "released": 0})
    assert state(3) == (False, "Nothing comes off yet")
    settings.preview = json.dumps(PREVIEW)
    assert state(3) == (True, "4 parts come off in 2 pieces")
    assert state(4) == (False, "Not simulated yet") and not state(5)[0] and not state(7)[0]
    assert state(8) == (True, "No result at the moment")
    settings.result = "312 parts move, 0 gave way under pressure, 0 connections opened on impact, 0 locked"
    assert state(4) == (True, "312 parts move")
    assert state(5) == state(7) == (False, "These settings are at their defaults")
    settings.fragment_size, settings.scale_feel = 12, 40
    assert state(5) == (True, "Changed: Fragment size, Scale feel") and not state(7)[0]
    settings.rest_mm += 1
    assert state(7) == (True, "Changed: Rest")
    assert state(6) == (False, "No group yet")
    select(bpy.context, [case.parts[4]])
    bpy.ops.breakbricks.group_from_selection()
    settings.groups[0].behaviour = "HOLD"
    assert state(6) == (True, "Groups: 1, holding: 1, anchored: 0")


def test_drawing_the_guide_asks_nothing_of_the_parts(full, monkeypatch):
    def refused(*_):
        raise AssertionError("the guide walks through the parts")
    for module, names in ((scene, ("load", "below", "find_parts", "ldraw_parts")), (bake, ("hand_layer",))):
        for name in names:
            monkeypatch.setattr(module, name, refused)
    for number in range(1, 9):
        at(number)


def test_the_texts_stay_short():
    for step in guide.STEPS:
        assert 2 <= len(step.points) <= 3 and len(step.title) <= 24
        assert all(len(text) <= 240 for text in (*step.points, step.attempt, *step.without)), step.title


def test_the_guide_waits_while_a_job_runs(case, monkeypatch):
    monkeypatch.setattr(guide.job, "State", SimpleNamespace(running=True))
    assert [e for e in at(4) if e[1:] == ["set", "enabled", False]]
