import os
import re

CORE = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "breakbricks", "bbcore")


def sources():
    for name in sorted(os.listdir(CORE)):
        if name.endswith(".py"):
            with open(os.path.join(CORE, name), encoding="utf-8") as handle:
                yield name, handle.read()


def test_bbcore_never_imports_bpy():
    for name, text in sources():
        assert not re.search(r"^\s*(import|from)\s+(bpy|mathutils|scipy)", text, re.M), name


def test_bbcore_imports_itself_relatively():
    for name, text in sources():
        assert not re.search(r"^\s*(import|from)\s+(bbcore|breakbricks)", text, re.M), name
