"""The panel is drawn from pieces the Start Guide uses too. Taken apart, it must look as before: panel_0.3.7.json holds
every layout call of 0.3.7 in six states; since 0.3.9 with shorter texts that fit a sidebar of the usual width."""
import json
import os

import bpy
import layout_trace
import ldraw_fixture

from breakbricks.bl import bake
from breakbricks.bl import panel as panel_module

KEPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "panel_0.3.7.json")
PREVIEW = {"opens": 3, "of": 9, "first": 2, "last": 8, "released": 4, "anchored": 5, "pieces": 2, "several": 1,
           "falls": 2}


def seen():
    """The panel's calls without the button of the guide, in a form JSON gives back unchanged"""
    found = [entry for entry in layout_trace.panel_trace() if entry[2] != ["breakbricks.guide_start"]]
    return json.loads(json.dumps(found))


def rich(case):
    """A model with everything the panel can show"""
    case.settings.preview = json.dumps(PREVIEW)
    case.activate(case.parts[4])
    bpy.ops.breakbricks.group_from_selection()
    case.activate(case.empty)
    bpy.ops.breakbricks.control_add()


def states(case, folder, monkeypatch):
    out = {}
    monkeypatch.setattr(panel_module.start, "draw", lambda layout, context: None)       # new in 0.3.9
    case.activate(case.parts[3])
    case.parts[3][bake.LOCKED] = True
    case.settings.zmbx_path = "//model.zmbx"
    case.settings.result = "5 parts move, 0 gave way under pressure, 0 connections opened on impact, 1 locked"
    case.settings.preview = json.dumps({"opens": 3, "chunks": 2, "released": 4})        # as 0.1.0 wrote it
    out["prepared"] = seen()
    rich(case)
    out["control"] = seen()
    with monkeypatch.context() as patch:
        for name, value in (("running", True), ("title", "Simulate"), ("text", "Frame 3"), ("share", 0.5)):
            patch.setattr(panel_module.State, name, value)
        out["running"] = seen()
    empty = ldraw_fixture.build("ref", str(folder))
    bpy.context.view_layer.objects.active = empty.children[0]
    out["ldraw_raw"] = seen()
    assert bpy.ops.breakbricks.prepare() == {"FINISHED"}
    out["ldraw_prepared"] = seen()
    bpy.context.view_layer.objects.active = None
    empty.breakbricks.folder = ""
    out["no_model"] = seen()
    return out


def test_the_full_panel_is_drawn_as_in_0_3_7(case, tmp_path, monkeypatch):
    found = states(case, tmp_path / "ldraw", monkeypatch)
    if not os.path.exists(KEPT):
        with open(KEPT, "w", encoding="utf-8", newline="\n") as handle:
            handle.write("{\n" + ",\n".join(f'"{name}": [\n' + ",\n".join(map(json.dumps, calls)) + "]"
                                            for name, calls in found.items()) + "}\n")
        raise AssertionError("written, run again")
    with open(KEPT, encoding="utf-8") as handle:
        kept = json.load(handle)
    assert found.keys() == kept.keys()
    for name, calls in found.items():
        assert calls == kept[name], name
