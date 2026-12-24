"""Texts set as blocks in the sidebar. A label of Blender is one line without justification or hyphenation: a text is
broken here line by line, the gaps between the words widened with thin and hair spaces, long words broken at the points
in hyphens.py. Taken from Renderbricker (same author, same licence)."""
import re

import blf

from . import hyphens

FILL_CHARS = (chr(0x2005), chr(0x2009), chr(0x200a))        # four-per-em, thin and hair space
BOX_MARGIN = 69                 # width of the sidebar minus this: a text in a box of the panel (at scale 1)
POINT_GAP = 1.2                 # between two points: about half a line
WORD = re.compile(r"(?<![\w/.\\<_-])[A-Za-z]{%d,}(?![\w/\\>_-]|\.\w)" % hyphens.MIN_WORD)     # not in file names


def hyphenated(text):
    """The text with "|" where its long words may break"""
    return WORD.sub(lambda found: hyphens.TABLE.get(found.group(0), found.group(0)), text)


def _blank(width, fills):
    """Fill characters that are together at most this wide, and how wide they are"""
    out, given = "", 0.0
    for wide, character in fills:
        while width - given >= wide:
            out += character
            given += wide
    return out, given


def _stretched(line, room, wid, fills):
    """The words of a line with the room left over shared among the gaps"""
    extra, given, out = room - wid(" ".join(line)), 0.0, line[0]
    for k, word in enumerate(line[1:], 1):
        pad, more = _blank(extra * k / (len(line) - 1) - given, fills)
        given += more
        out += " " + pad + word
    return out


def _lines(words, room, wid):
    """The words shared out over lines no wider than room"""
    lines, line, words = [], [], list(words)
    while words:
        word = words.pop(0)
        parts = [part for part in re.split(r"\||(?<=[A-Za-z]-)(?=[A-Za-z])", word) if part]
        whole = "".join(parts)
        if wid(" ".join([*line, whole])) <= room:
            line.append(whole)
            continue
        for k in range(len(parts) - 1, 0, -1):              # the last point that lets the line end there
            head = "".join(parts[:k])
            head += "" if head.endswith("-") else "-"
            if wid(" ".join([*line, head])) <= room:
                line.append(head)
                words.insert(0, "|".join(parts[k:]))
                break
        else:
            if line:
                words.insert(0, word)
            else:
                line.append(whole)                          # wider than a line and no point fits: alone on its line
        lines.append(line)
        line = []
    return lines + [line] if line else lines


def set_block(text, wid, avail, fills, prefix=""):
    """The text as lines that fill avail. wid(text) measures, fills: (width, character) of the blanks that widen the
    gaps, widest first. The lines after the first are indented by the prefix; the last one is not stretched"""
    lead, space = wid(prefix) if prefix else 0.0, wid(" ")
    indent = _blank(lead, [(space, " "), *fills])[0] if space > 0 else " " * len(prefix)
    lines = _lines(text.split(" "), avail - lead, wid)
    return [(indent if k else prefix)
            + (" ".join(line) if k == len(lines) - 1 or len(line) < 2 else _stretched(line, avail - lead, wid, fills))
            for k, line in enumerate(lines)]


def measure(context, margin=BOX_MARGIN):
    """(wid, avail, fills) for set_block: the font of the panel and the width of the sidebar"""
    system, styles = context.preferences.system, context.preferences.ui_styles
    blf.size(0, (styles[0].widget.points if len(styles) else 11) * system.ui_scale)

    def wid(text):
        return blf.dimensions(0, text)[0]
    fills = sorted(((wid(c), c) for c in FILL_CHARS if wid(c) > 0), reverse=True)
    return wid, (context.region.width if context.region else 300) - margin * system.ui_scale, fills


def justified_bullets(layout, items, context, prefix="•  ", margin=BOX_MARGIN, gap=POINT_GAP):
    """Explanations as points, each a block, with a small gap between two"""
    wid, avail, fills = measure(context, margin)
    column = layout.column(align=True)
    column.scale_y = 0.8
    for k, text in enumerate(items):
        if k and gap:
            column.separator(factor=gap)
        for line in set_block(hyphenated(text), wid, avail, fills, prefix):
            column.label(text=line)


def status(layout, ok, text):
    """Whether a step is done: a tick, or what is missing in red"""
    row = layout.row()
    row.alert = not ok
    row.label(text=text, icon="CHECKMARK" if ok else "INFO")
