"""An LDraw model file as text: read it, find its part lines, write it again with some lines changed.

    read(path)                 the model's Document: .ldr, .mpd, .dat as they are; .io: its model.ldr
    parse(data)                bytes -> Document
    subfile(document, name)    a submodel of an .mpd by name
    matrix_of(numbers)         the 12 numbers of a type 1 line -> four rows (LDU)
    numbers_from(rows)         four rows (LDU) -> 12 numbers as LDraw writes them
    ref_line(colour, numbers, target, newline)
    render(document, replace)  the file's bytes: every line as read unless replaced
    write(path, data, extra)   the bytes to a file; an .io gets them as its model.ldr

A file is kept line by line with its own line ends and its bytes (surrogateescape): a model read and rendered without
changes is the same file, byte for byte - comments, steps, colours, meta lines and an inline geometry of LDraw
programs are never touched. Only type 1 lines (a part or a submodel placed with a colour and a matrix) are parsed:

    1 <colour> x y z a b c d e f g h i <file>

In an .mpd every "0 FILE <name>" starts a submodel; the first is the main model. A Studio .io is a zip whose
model.ldr is such a file with a byte order mark.

No bpy: tested with system Python (tests/test_ldraw_file.py)."""
import io
import os
import re
import zipfile

BOM = b"\xef\xbb\xbf"
IO_MODEL = "model.ldr"
# a type 1 line: colour, 12 numbers, the file name (it may hold spaces)
REF = re.compile(r"^\s*1\s+(\S+)\s+(\S+(?:\s+\S+){11})\s+(\S(?:.*\S)?)\s*$")
FILE = re.compile(r"^\s*0\s+FILE\s+(\S(?:.*\S)?)\s*$", re.IGNORECASE)
# Blender keeps a transform in single precision: a moved part comes back as -23.999999. Positions are written with
# four decimals (0.0001 LDU = 0.04 um), the turn's nine numbers with six (cos 45 degrees = 0.707107)
POSITION_DECIMALS = 4
DECIMALS = 6


class LDrawFileError(Exception):
    """A file cannot be read as an LDraw model. The text is shown to the user."""


class Ref:
    """A type 1 line: its index in its subfile, colour, numbers and file name as written."""
    __slots__ = ("colour", "line", "numbers", "target")

    def __init__(self, line, colour, numbers, target):
        self.line, self.colour, self.numbers, self.target = line, colour, numbers, target


class SubFile:
    """The main model of an .ldr, or one "0 FILE" section of an .mpd: its name (None for a plain .ldr) and lines."""

    def __init__(self, name):
        self.name = name
        self.lines = []                  # the lines as read, each with its line end
        self.refs = []                   # its type 1 lines

    def add(self, line):
        found = REF.match(line)
        if found:
            self.refs.append(Ref(len(self.lines), found.group(1), found.group(2).split(), found.group(3)))
        self.lines.append(line)


class Document:
    def __init__(self, bom, head, files):
        self.bom = bom                   # the file began with a byte order mark
        self.head = head                 # lines before the first "0 FILE" of an .mpd (normally none)
        self.files = files


def key(name):
    """A file name as LDraw compares them: case and the kind of slash do not count."""
    return name.replace("\\", "/").strip().lower()


def parse(data):
    bom = data.startswith(BOM)
    text = data[len(BOM):].decode("utf-8", "surrogateescape") if bom else data.decode("utf-8", "surrogateescape")
    lines = text.splitlines(keepends=True)
    head, files = [], []
    if not any(FILE.match(line) for line in lines):
        files.append(SubFile(None))
    for line in lines:
        found = FILE.match(line)
        if found:
            files.append(SubFile(found.group(1)))
        if files:
            files[-1].add(line)
        else:
            head.append(line)
    if not files:
        files.append(SubFile(None))
    return Document(bom, head, files)


STUDIO_PASSWORD = b"soho0909"       # the ZipCrypto password of encrypted Studio .io files (as ldr_tools lib.rs)


def read_bytes(path, entry=None):
    """The bytes of a model: the file itself, or the model.ldr of a Studio .io (entry: another file of the .io,
    such as model2.ldr, which carries Studio's own copies of the parts with BrickLink's names)."""
    if os.path.splitext(path)[1].lower() == ".io":
        try:
            with zipfile.ZipFile(path) as archive:
                # older Studio versions encrypt the zip under a fixed password; it is ignored for a plain entry
                return archive.read(entry or IO_MODEL, pwd=STUDIO_PASSWORD)
        except (zipfile.BadZipFile, KeyError, RuntimeError) as error:
            raise LDrawFileError(f"{os.path.basename(path)} is not a Studio model that can be read: {error}") from error
    with open(path, "rb") as handle:
        return handle.read()


def read(path, entry=None):
    return parse(read_bytes(path, entry))


def subfile(document, name):
    """The submodel of that name (as LDraw compares names), or None."""
    wanted = key(name)
    return next((sub for sub in document.files if sub.name is not None and key(sub.name) == wanted), None)


def matrix_of(numbers):
    """x y z a b c d e f g h i -> four rows of the matrix, translation in the last column (LDU)."""
    x, y, z, a, b, c, d, e, f, g, h, i = (float(v) for v in numbers)
    return [[a, b, c, x], [d, e, f, y], [g, h, i, z], [0.0, 0.0, 0.0, 1.0]]


def number(value, decimals=DECIMALS):
    """A number as LDraw programs write it: at most six decimals, no trailing zeros, never -0."""
    text = f"{round(float(value), decimals):.{decimals}f}".rstrip("0").rstrip(".")
    return "0" if text in ("-0", "") else text


def numbers_from(rows):
    """Four rows (LDU) -> the 12 numbers of a type 1 line."""
    return ([number(rows[i][3], POSITION_DECIMALS) for i in range(3)]
            + [number(v) for v in (*rows[0][:3], *rows[1][:3], *rows[2][:3])])


def ref_line(colour, numbers, target, newline="\r\n"):
    return f"1 {colour} {' '.join(numbers)} {target}{newline}"


def newline_of(document):
    """The line end the file uses (that of its first line), for lines written new."""
    for sub in document.files:
        for line in sub.lines:
            stripped = line.rstrip("\r\n")
            if stripped != line:
                return line[len(stripped):]
    return "\r\n"


def render(document, replace=None):
    """The file's bytes. replace: {(subfile index, line index): [lines]} - a line replaced by these lines (none
    deletes it, several add lines in its place)."""
    replace = replace or {}
    out = list(document.head)
    for file_index, sub in enumerate(document.files):
        for line_index, line in enumerate(sub.lines):
            out.extend(replace.get((file_index, line_index), (line,)))
    data = "".join(out).encode("utf-8", "surrogateescape")
    return BOM + data if document.bom else data


def write(path, data, extra=None):
    """Write a model's bytes: an .ldr / .mpd as they are; an .io as a zip with them as model.ldr (with a byte order
    mark, as Studio writes it) and the files of extra ({name in the zip: bytes}, e.g. a source .io's CustomParts).
    Written to a temporary file first and moved into place."""
    temporary = path + ".writing"
    if os.path.splitext(path)[1].lower() == ".io":
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr(IO_MODEL, data if data.startswith(BOM) else BOM + data)
            for name, content in (extra or {}).items():
                archive.writestr(name, content)
        data = buffer.getvalue()
    with open(temporary, "wb") as handle:
        handle.write(data)
    os.replace(temporary, path)


def io_extras(path):
    """The custom parts a Studio .io carries ({name: bytes}): kept when the model is saved as .io again. Studio's own
    other files of the model (model2.ldr, modelv2.ldr, model.lxfml, the thumbnail) describe the model as it was and
    are not carried over."""
    if os.path.splitext(path)[1].lower() != ".io":
        return {}
    with zipfile.ZipFile(path) as archive:
        return {name: archive.read(name) for name in archive.namelist()
                if name.replace("\\", "/").lower().startswith("customparts/") and not name.endswith("/")}
