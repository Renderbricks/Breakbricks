"""What a draw function does with its layout, written down call by call: no window needed. An entry is [number of the
layout, name, arguments, named arguments]; an operator has a fifth part, what was set on it afterwards. Only what makes
a new layout is numbered, so one more button moves nothing else."""
import bpy

from breakbricks.bl import panel

LAYOUTS = ("box", "row", "column", "split", "column_flow", "grid_flow")
ICONS = {item.identifier for item in bpy.types.UILayout.bl_rna.functions["label"].parameters["icon"].enum_items}


def plain(value):
    return type(value).__name__ if isinstance(value, bpy.types.bpy_struct) else value


class Settable:
    """The properties of a drawn operator"""
    def __init__(self, into):
        object.__setattr__(self, "_into", into)

    def __setattr__(self, name, value):
        self._into[name] = value


class Recorder:
    def __init__(self, entries, counter, number=0):
        for name, value in (("_entries", entries), ("_counter", counter), ("_number", number)):
            object.__setattr__(self, name, value)

    def __setattr__(self, name, value):
        assert name in bpy.types.UILayout.bl_rna.properties, name
        self._entries.append([self._number, "set", name, value])

    def __getattr__(self, name):
        assert name in bpy.types.UILayout.bl_rna.functions or hasattr(bpy.types.UILayout, name), name

        def call(*args, **more):
            check(name, args, more)
            entry = [self._number, name, [plain(a) for a in args], {k: plain(more[k]) for k in sorted(more)}]
            self._entries.append(entry)
            if name == "operator":
                entry.append({})
                return Settable(entry[4])
            if name in LAYOUTS:
                self._counter[0] += 1
                return Recorder(self._entries, self._counter, self._counter[0])
            return None
        return call


def check(name, args, more):
    """Wrong names show here, as they would in Blender's console"""
    assert more.get("icon", "NONE") in ICONS, more["icon"]
    if name == "operator":
        group, operator = args[0].split(".")
        assert operator in dir(getattr(bpy.ops, group)), args[0]
    elif name == "prop":
        assert args[1] in args[0].bl_rna.properties, args[1]
    elif name == "template_list":
        assert hasattr(args[2], args[3]) and hasattr(args[4], args[5])


def trace(draw, *args):
    """Every call draw(layout, *args) makes on its layout, in order"""
    entries = []
    draw(Recorder(entries, [0]), *args)
    return entries


def panel_trace():
    """The same for the whole panel"""
    def draw(layout):
        stand_in = type("Panel", (), {"layout": layout})
        panel.BREAKBRICKS_PT_main.draw(stand_in, bpy.context)
    return trace(draw)


def operators(entries):
    return [e[2][0].removeprefix("breakbricks.") for e in entries if e[1] == "operator"]


def fields(entries):
    return [e[2][1] for e in entries if e[1] == "prop"]


def labels(entries):
    return [e[3]["text"] for e in entries if e[1] == "label"]
