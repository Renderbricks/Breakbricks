"""Hyphenation points for the texts of the Start Guide: writes breakbricks/bl/hyphens.py. Blender has no dictionary, so
the long words of guide.py are looked up here, once, when a text has changed.

python tools/hyphenate_guide.py [--check]     --check writes nothing and fails if the table is out of date

Needs: pip install pyphen. Taken from Renderbricker."""
import ast
import os
import re
import sys

BL = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "breakbricks", "bl")
GUIDE, OUT = os.path.join(BL, "guide.py"), os.path.join(BL, "hyphens.py")
MIN_WORD = 6
# what the dictionary does not know or breaks badly
OWN = {"Breakbricks": "Break|bricks", "Mecabricks": "Meca|bricks", "keyframes": "key|frames", "timeline": "time|line",
       "GitHub": "GitHub", "Discord": "Dis|cord", "Documentation": "Doc|u|men|ta|tion", "breakbricks": "breakbricks",
       "pressed": "pressed", "changed": "changed", "Changed": "Changed", "Sphere": "Sphere", "shapes": "shapes",
       "pieces": "pieces", "frames": "frames", "chunks": "chunks", "breaks": "breaks", "Breaks": "Breaks",
       "importer": "im|port|er", "animated": "an|i|mat|ed", "selected": "se|lect|ed", "Selected": "Se|lect|ed",
       "prepared": "pre|pared", "released": "re|leased", "Released": "Re|leased", "locked": "locked",
       "simulated": "sim|u|lat|ed", "anchors": "an|chors", "tested": "test|ed", "through": "through", "millimetres": "mil|li|me|tres"}


def texts():
    """Every string of STEPS and FEEDBACK, read from the source: guide.py imports bpy"""
    with open(GUIDE, encoding="utf-8") as handle:
        tree = ast.parse(handle.read())
    return [part.value for node in tree.body if isinstance(node, ast.Assign)
            and getattr(node.targets[0], "id", "") in ("STEPS", "FEEDBACK")
            for part in ast.walk(node.value) if isinstance(part, ast.Constant) and isinstance(part.value, str)]


def source():
    import pyphen
    known = pyphen.Pyphen(lang="en_US")
    words = sorted({word for text in texts() for word in re.findall(rf"[A-Za-z]{{{MIN_WORD},}}", text)})
    rows = "".join(f'    "{word}": "{OWN.get(word) or known.inserted(word, hyphen="|")}",\n' for word in words)
    return ('"""Where the long words of the Start Guide may break ("|"). Written by tools/hyphenate_guide.py from the texts '
            f'in\nguide.py: change a text or the list OWN there and run it again."""\nMIN_WORD = {MIN_WORD}\nTABLE = {{\n'
            f'{rows}}}\n')


if __name__ == "__main__":
    if not os.path.exists(GUIDE):
        sys.exit("there is no guide.py")
    wanted = source()
    if "--check" in sys.argv:
        with open(OUT, encoding="utf-8") as handle:
            same = handle.read() == wanted
        sys.exit(0 if same else "hyphens.py is out of date: run tools/hyphenate_guide.py")
    with open(OUT, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(wanted)
