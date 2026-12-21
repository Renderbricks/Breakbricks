import json
import os

import bpy
import ldraw_fixture
import numpy as np
from shot import drain
from test_prepare import refused

import breakbricks
from breakbricks.bl import panel as panel_module
from breakbricks.bl import pipeline, sample, scene


def entries(case, name):
    return json.loads(case.empty.get(name) or "[]")


def plan(case):
    prepared = scene.load(case.empty)
    first, last = bpy.context.scene.frame_start, bpy.context.scene.frame_end
    sampled = drain(sample.sample(bpy.context, prepared, first, last))
    return (*pipeline.plan(bpy.context, prepared, sampled, first, last), prepared)


def border(case, numbers):
    pairs = pipeline.used_net(scene.load(case.empty)).pairs
    return sorted(pair for pair in {tuple(p) for p in pairs.tolist()} if (pair[0] in numbers) != (pair[1] in numbers))


def test_panel_title_carries_the_version():
    assert panel_module.BREAKBRICKS_PT_main.bl_label == "Breakbricks 0.3.5" == f"Breakbricks {breakbricks.VERSION}"


def test_plus_adds_the_collection_of_the_selected_object(case):
    case.activate(case.parts[3])
    home = case.parts[3].users_collection[0]
    assert bpy.ops.breakbricks.group_add() == {"FINISHED"}
    assert case.settings.groups[0].collection == home
    assert "already" in refused(bpy.ops.breakbricks.group_add) and len(case.settings.groups) == 1
    assert bpy.ops.breakbricks.group_remove() == {"FINISHED"} and not case.settings.groups


def test_collider_plus_takes_the_obstacle_not_the_model(case):
    case.activate(case.parts[3])
    assert "not the model" in refused(bpy.ops.breakbricks.collider_add)
    home = bpy.data.collections.new("Table")
    bpy.context.scene.collection.children.link(home)
    table = bpy.data.objects.new("Table", bpy.data.meshes.new("Table"))
    home.objects.link(table)
    case.activate(table)
    assert bpy.ops.breakbricks.collider_add() == {"FINISHED"}       # the only prepared model is meant
    assert case.settings.colliders[0].collection == home and not case.settings.floor


def test_group_from_selection_moves_and_lists(case):
    home = case.empty.users_collection[0]
    case.activate(case.parts[3], case.parts[4])
    bpy.ops.breakbricks.group_from_selection()
    new = case.settings.groups[0].collection
    assert {ob.name for ob in new.objects} == {case.parts[3].name, case.parts[4].name}
    assert case.parts[3].users_collection == (new,) and new.name in home.children


def test_order_of_the_groups_can_be_changed(case):
    for number in (3, 4):
        case.activate(case.parts[number])
        bpy.ops.breakbricks.group_from_selection()
    names = [g.collection.name for g in case.settings.groups]
    bpy.ops.breakbricks.group_move(up=True)
    assert [g.collection.name for g in case.settings.groups] == names[::-1] and case.settings.group_index == 0


def test_control_add_makes_a_ball_in_the_control_collection(case):
    bpy.context.scene.cursor.location = (1, 2, 3)
    bpy.ops.breakbricks.control_add()
    ob = bpy.context.active_object
    assert ob.empty_display_type == "SPHERE" and tuple(ob.location) == (1, 2, 3)
    assert abs(ob.empty_display_size - 0.05) < 1e-6 and ob.name in case.settings.controls.objects
    assert scene.active_model(bpy.context) == case.empty            # the panel stays on the model


def test_fasten_cut_release_write_overrides(case):
    case.activate(case.parts[40], case.parts[9], case.parts[60])
    bpy.ops.breakbricks.fasten()
    assert entries(case, "bb_fastened") == [[9, 40], [40, 60]]
    case.activate(case.parts[50])
    want = border(case, {50})
    bpy.ops.breakbricks.cut()
    assert entries(case, "bb_break") == [[*pair, "start"] for pair in want] and want
    bpy.context.scene.frame_set(33)
    bpy.ops.breakbricks.release_at_frame()
    assert entries(case, "bb_break") == [[*pair, 33] for pair in want]
    bpy.ops.breakbricks.clear_overrides()
    assert not entries(case, "bb_break") and len(entries(case, "bb_fastened")) == 2


def test_overrides_survive_a_new_prepare(case, zmbx):
    case.activate(case.parts[40], case.parts[9])
    bpy.ops.breakbricks.fasten()
    case.activate(case.parts[50])
    bpy.ops.breakbricks.cut()
    before = entries(case, "bb_fastened"), entries(case, "bb_break")
    case.settings.zmbx_path = zmbx
    assert bpy.ops.breakbricks.prepare() == {"FINISHED"}
    assert (entries(case, "bb_fastened"), entries(case, "bb_break")) == before
    net, frames, *_ = plan(case)
    assert [9, 40] in net.pairs.tolist()
    assert (frames[(net.pairs == 50).any(1)] == pipeline.FROM_START).all()


def test_release_at_frame_moves_the_selection_as_one_piece(case):
    bpy.context.scene.frame_end = 60
    prepared = scene.load(case.empty)
    top = np.argsort(-pipeline.lowest(prepared))
    net = pipeline.used_net(prepared).pairs
    start = int(top[0])                                             # a part and its neighbours
    some = {start} | {int(b) for a, b in net if a == start} | {int(a) for a, b in net if b == start}
    case.activate(*[case.parts[n] for n in some])
    bpy.context.scene.frame_set(25)
    bpy.ops.breakbricks.release_at_frame()
    *_, result, _, _ = plan(case)
    row = int(np.searchsorted(result.frames, 25, "right")) - 1
    assert result.frames[row] == 25 and len({int(result.labels[row][n]) for n in some}) == 1
    assert result.dynamic[row][list(some)].all() and not result.dynamic[0].any()


def test_select_loose(case):
    bpy.ops.breakbricks.select_loose()
    assert sum(ob.select_get() for ob in case.parts) == 4


def test_operators_refuse_without_a_prepared_model(raw):
    for name in ("preview", "simulate", "apply_repair", "check_rest", "control_add", "fasten", "lock", "restore"):
        assert not getattr(bpy.ops.breakbricks, name).poll(), name
    assert bpy.ops.breakbricks.prepare.poll()


def drawn():
    """What the panel shows now. No window here: a stand-in for the layout records the calls, so that a wrong property
    or operator name shows. (names of the calls, texts of the labels, names of the properties)"""
    class Layout:
        calls, labels, fields = [], [], []

        def __getattr__(self, name):
            def call(*args, **more):
                if name == "operator":
                    group, operator = args[0].split(".")
                    assert hasattr(getattr(bpy.types, f"{group.upper()}_OT_{operator}"), "bl_rna")
                elif name == "label":
                    Layout.labels.append(more["text"])
                elif name == "prop":
                    assert args[1] in args[0].bl_rna.properties, args[1]
                    Layout.fields.append(args[1])
                elif name == "template_list":
                    assert hasattr(args[2], args[3]) and hasattr(args[4], args[5])
                Layout.calls.append(name)
                return Layout()
            return call

    class Panel:
        layout = Layout()

    panel_module.BREAKBRICKS_PT_main.draw(Panel, bpy.context)
    return Layout.calls, Layout.labels, Layout.fields


def test_the_panel_draws_in_every_state(case, monkeypatch):
    calls, labels, fields = drawn()
    assert calls.count("box") == 7 and "zmbx_path" in fields and "254 parts, 429 connections" in labels
    case.settings.preview = json.dumps({"opens": 3, "chunks": 2, "released": 4})         # a preview by 0.1.0
    drawn()
    bpy.ops.breakbricks.control_add()
    bpy.ops.breakbricks.preview()
    drawn()
    monkeypatch.setattr(panel_module.State, "running", True)
    assert "progress" in drawn()[0]


def test_an_ldraw_model_asks_for_no_file(tmp_path):
    empty = ldraw_fixture.build("ref", str(tmp_path))
    bpy.context.view_layer.objects.active = empty.children[0]
    line = "LDraw model: its parts are read from the scene"
    _, labels, fields = drawn()
    assert line in labels and "zmbx_path" not in fields
    assert bpy.ops.breakbricks.prepare() == {"FINISHED"}
    _, labels, fields = drawn()
    assert line in labels and "zmbx_path" not in fields
    print("panel:", labels)
    for text in ("11 parts, 9 connections", "3 parts without a known connection", "1 objects are no LDraw parts"):
        assert text in labels
    bpy.context.view_layer.objects.active = None
    empty.breakbricks.folder = ""
    assert "Select a part of a Mecabricks or LDraw model" in drawn()[1]


def test_registering_twice_leaves_nothing_behind():
    breakbricks.unregister()
    assert not hasattr(bpy.types.Object, "breakbricks") and not hasattr(bpy.types, "BREAKBRICKS_PT_main")
    breakbricks.register()
    assert hasattr(bpy.types.Object, "breakbricks")
    assert os.path.isdir(os.path.dirname(breakbricks.__file__))
