"""The documentation keeps up with the add-on: every button and setting is in REFERENCE.md, every message in
TROUBLESHOOTING.md, and every link leads somewhere."""
import ast
import glob
import os
import re

import bpy
import layout_trace
from checkout import ROOT
from test_panel_snapshot import rich

from breakbricks import bl
from breakbricks.bl import props

DOCS = os.path.join(ROOT, "docs")
FILES = ("QUICKSTART", "TUTORIAL", "REFERENCE", "TROUBLESHOOTING", "KNOWN_ISSUES", "GLOSSARY")
# what a model keeps for itself, and the lists, whose buttons and rows are described one by one
HIDDEN = {"zmbx_found", "folder", "groups", "group_index", "controls", "colliders", "collider_index", "summary",
          "preview", "result", "collection"}
KINDS = ((props.BreakbricksModel, ""), (props.BreakbricksControl, "control_"), (props.BreakbricksGroup, "group_"))
BY_HAND = {"control_shape": "Shape", "control_size": "Size"}        # Blender's own properties of an Empty
# messages the search below does not find: made in the core, or put together elsewhere
EXTRA = {
    "bbcore/prepare.py": ("The scene does not match the file", "There is no file ", " parts, the model in the scene ",
                          "The model's scale must be the same on all three axes", "No part of this model is connected"),
    "vendor/renderbricks_editor/zmbx.py": (" is no readable .zmbx (",),
    "bl/sample.py": (" is disabled in viewports or not in the view layer and left out", " has no faces and is no obstacle",
                     " changes its size: ", " has the size zero at times and does not push"),
    "bl/__init__.py": ("Breakbricks is already enabled from another installation",),
    "bl/scene.py": ("These parts belong to no Empty", "This model is made of Geometry Nodes instances",
                    "Select a part of a Mecabricks or LDraw model"),
}
EXEMPT = {                      # good news, and grey buttons: these are explained together
    "… parts move", "… connections", "… parts are back in their place", "Everything lies firmly",
    "… parts, … connections, … fastened by touch",
    "Update repository added. Now uninstall this copy and install Breakbricks from it"}


def read(name):
    with open(os.path.join(ROOT, name), encoding="utf-8") as handle:
        return handle.read()


def entries():
    """{anchor: (heading, text)} of REFERENCE.md"""
    found = re.findall(r'^### ([^\n]+)\n<a id="(\w+)"></a>\n(.*?)(?=^##|\Z)', read("docs/REFERENCE.md"), re.M | re.S)
    assert len(found) == len({anchor for _, anchor, _ in found})
    return {anchor: (heading, text) for heading, anchor, text in found}


def said(node):
    """The texts a message can become; an inserted value reads "…"."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return [node.value]
    if isinstance(node, ast.JoinedStr):
        return ["".join(part.value if isinstance(part, ast.Constant) else "…" for part in node.values)]
    if isinstance(node, ast.IfExp):
        return said(node.body) + said(node.orelse)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        return [a + b for a in said(node.left) for b in said(node.right)]
    return []


def messages():
    """What the Blender side can tell the user, except what a grey button says"""
    out = set()
    for path in glob.glob(os.path.join(os.path.dirname(bl.__file__), "*.py")):
        with open(path, encoding="utf-8") as handle:
            tree = ast.parse(handle.read())
        for call in ast.walk(tree):
            if not isinstance(call, ast.Call):
                continue
            name = getattr(call.func, "attr", getattr(call.func, "id", ""))
            if name == "UserError":
                out.update(said(call.args[0]))
            elif name == "report" and len(call.args) == 2:
                out.update(said(call.args[1]))
            elif name == "label" and any(k.arg == "icon" and getattr(k.value, "value", "") == "ERROR" for k in call.keywords):
                out.update(said(next(k.value for k in call.keywords if k.arg == "text")))
    return out


def test_reference_has_every_button_and_setting(case):
    known, wanted = entries(), dict(BY_HAND)
    for cls in bl.CLASSES:
        if issubclass(cls, bpy.types.Operator) and "INTERNAL" not in getattr(cls, "bl_options", ()):
            wanted["op_" + cls.bl_idname.split(".")[1]] = cls.bl_label
    for kind, before in KINDS:
        for prop in kind.bl_rna.properties:
            if prop.identifier not in HIDDEN | {"rna_type", "name"}:
                wanted[before + prop.identifier] = prop.name
                if prop.type == "ENUM":
                    assert all(item.name in known[before + prop.identifier][1] for item in prop.enum_items), prop.name
    assert {anchor: heading for anchor, (heading, _) in known.items()} == wanted
    assert "Locked parts too" in known["op_restore"][1]
    rich(case)
    drawn = {field for field in layout_trace.fields(layout_trace.panel_trace())} - {"empty_display_type", "empty_display_size"}
    assert not drawn & HIDDEN and drawn <= {anchor.removeprefix("control_") for anchor in wanted}
    names = {prop.identifier for kind, _ in KINDS for prop in kind.bl_rna.properties}
    assert names >= HIDDEN


def test_troubleshooting_has_every_message():
    text = read("docs/TROUBLESHOOTING.md")
    headed = {title for line in re.findall(r"^### (.+)$", text, re.M) for title in re.findall(r'"([^"]+)"', line)}
    found = {message.strip() for message in messages()}
    missing = {m for m in found - EXEMPT if not any(m.startswith(title.rstrip(".")) for title in headed)}
    assert not missing, "\n".join(sorted(missing))
    assert found >= EXEMPT
    for file, parts in EXTRA.items():
        source = read("breakbricks/" + file)
        for part in parts:
            assert part in source, (file, part)
            assert any(part.strip(" (") in title for title in headed), part
    known = found | {title for title in headed for parts in EXTRA.values() for part in parts if part.strip(" (") in title}
    assert not {title for title in headed if not any(m.startswith(title.rstrip(".")) for m in known)}


def test_the_docs_are_there_and_their_links_lead_somewhere():
    readme = read("README.md")
    for name in FILES:
        assert f"docs/{name}.md" in readme, name
    for page in ("README.md", *(f"docs/{name}.md" for name in FILES)):
        text = read(page)
        for link in re.findall(r"\]\(([^)\s]+)\)", text):
            if link.startswith("http"):
                continue
            file, _, anchor = link.partition("#")
            target = os.path.normpath(os.path.join(ROOT, os.path.dirname(page), file)) if file else os.path.join(ROOT, page)
            assert os.path.exists(target), (page, link)
            if anchor:
                with open(target, encoding="utf-8") as handle:
                    there = handle.read()
                heads = {re.sub(r"[^\w\- ]", "", h.lower()).replace(" ", "-") for h in re.findall(r"^#+ (.+)$", there, re.M)}
                assert anchor in heads | set(re.findall(r'<a id="(\w+)">', there)), (page, link)
