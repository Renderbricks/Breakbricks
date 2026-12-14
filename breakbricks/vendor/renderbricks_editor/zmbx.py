"""A Mecabricks model file: read it, write it, and say which of its blocks a list of parts needs.

A .zmbx is a zip with one entry, scene.mbx, a JSON document:

    metadata        version [2, 0, 0], date, generator
    details         the shared meshes of studs, pins, tubes and logos
    parts           the placed parts: type, version, scope, id, configuration, matrix, objectIndex, material
    configurations  part types by part version and name: which geometry, which maps
    geometries      meshes by part version and file name
    textures        images (base64) by version, scope and kind

configurations, geometries and textures are "the blocks". A part names its configuration; a configuration names its
geometry and its maps; a part's material names its print. used() follows these names, keep_blocks() gives the blocks
for the parts that are left, subset() takes some parts out of a file with exactly what they use, merge_blocks() joins
the blocks of two source files.

No bpy in this file: it is tested with system Python (tests/test_zmbx.py) and can serve other hosts.
Start reading at keep_blocks()."""
import hashlib
import json
import os
import zipfile

SCENE = "scene.mbx"
BLOCKS = ("configurations", "geometries", "textures")


class ZmbxError(Exception):
    """A model file cannot be read or written as asked. The text is shown to the user."""


def read_scene(path):
    """The content of scene.mbx of a .zmbx file as a dict."""
    try:
        with zipfile.ZipFile(path) as archive:
            return json.loads(archive.read(SCENE))
    except (OSError, KeyError, ValueError, zipfile.BadZipFile) as error:
        raise ZmbxError(f"{os.path.basename(path)} is no readable .zmbx ({error})") from error


def fingerprint(path):
    """SHA-256 and size of a file: how a model recognises its source file again."""
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return {"sha256": digest.hexdigest(), "size": os.path.getsize(path)}


def write_scene(path, scene):
    """Write a scene as a .zmbx: beside the target as a temporary file, read back and checked, then moved into place,
    so a failed write never leaves half a file under the target's name."""
    folder = os.path.dirname(os.path.abspath(path))
    if not os.path.isdir(folder):
        raise ZmbxError(f"the folder {folder} does not exist")
    temporary = path + ".tmp"
    try:
        with zipfile.ZipFile(temporary, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
            archive.writestr(SCENE, json.dumps(scene, separators=(",", ":")))
        if len(read_scene(temporary).get("parts", ())) != len(scene["parts"]):
            raise ZmbxError(f"{os.path.basename(path)} did not read back with its {len(scene['parts'])} parts")
        os.replace(temporary, path)
    except OSError as error:
        raise ZmbxError(f"{os.path.basename(path)} could not be written ({error})") from error
    finally:
        if os.path.exists(temporary):
            os.remove(temporary)


def names_in(obj, found):
    """Every string in obj (keys and values), with the file name of a path as well."""
    if isinstance(obj, dict):
        for key, value in obj.items():
            found.add(key)
            names_in(value, found)
    elif isinstance(obj, list):
        for value in obj:
            names_in(value, found)
    elif isinstance(obj, str):
        found.add(obj)
        if "/" in obj:
            found.add(obj.rsplit("/", 1)[1])
    return found


def used(scene, parts):
    """What parts use of a scene: (configuration names by version, geometry names by version, texture names)."""
    pool = scene["configurations"]
    configurations = {}
    for part in parts:
        name = part["configuration"]
        # a flexible part ("custom") has no version: its configuration is taken from every version that has it
        versions = [str(part["version"])] if "version" in part else [v for v in pool if name in pool[v]]
        for version in versions:
            if name in pool.get(version, {}):
                configurations.setdefault(version, set()).add(name)
    grown = True
    while grown:                                         # configurations named by configurations
        grown = False
        for version, kept in configurations.items():
            named = names_in([pool[version][name] for name in kept], set()) & pool[version].keys()
            if not named <= kept:
                kept |= named
                grown = True
    names = names_in(parts, set())
    geometries = {}
    for version, kept in configurations.items():
        of_version = names_in([pool[version][name] for name in kept], set())
        names |= of_version
        geometries[version] = {name for name in scene["geometries"].get(version, {}) if name in of_version}
    return configurations, geometries, names


def keep_blocks(scene, parts):
    """The blocks of a source file for the parts that are left of it: every entry these parts use, and every entry
    no part of the file used (left alone, because its use is not known). With all parts of the file this is the
    file's blocks, so an unchanged model is written back unchanged."""
    now_configurations, now_geometries, now_textures = used(scene, parts)
    was_configurations, was_geometries, was_textures = used(scene, scene["parts"])

    def two_levels(block, now, was):
        out = {}
        for version, group in scene[block].items():
            kept = {name: value for name, value in group.items()
                    if name in now.get(version, ()) or name not in was.get(version, ())}
            if kept or not group:                        # a version emptied here goes, one empty in the file stays
                out[version] = kept
        return out

    def textures(tree):
        out = {}
        for key, value in tree.items():
            if isinstance(value, dict):
                out[key] = textures(value)
            elif key in now_textures or key not in was_textures:
                out[key] = value
        return out

    return {"configurations": two_levels("configurations", now_configurations, was_configurations),
            "geometries": two_levels("geometries", now_geometries, was_geometries),
            "textures": textures(scene["textures"])}


def subset(scene, parts):
    """A scene with some of a file's parts and exactly what they use - a library entry taken out of its file. Unlike
    keep_blocks nothing stays that these parts do not use; metadata, details and anything else are the file's."""
    configurations, geometries, names = used(scene, parts)

    def textures(tree):
        out = {}
        for key, value in tree.items():
            if isinstance(value, dict):
                kept = textures(value)
                if kept:
                    out[key] = kept
            elif key in names:
                out[key] = value
        return out

    out = dict(scene)
    out["parts"] = list(parts)
    out["configurations"] = {version: {name: value for name, value in scene["configurations"][version].items() if name in kept}
                             for version, kept in configurations.items()}
    out["geometries"] = {version: {name: value for name, value in scene["geometries"].get(version, {}).items() if name in kept}
                         for version, kept in geometries.items()}
    out["textures"] = textures(scene["textures"])
    return out


def merge_blocks(target, addition, target_name, addition_name):
    """Add the blocks of another source to target (in place). The same name with other content in both stops with a
    ZmbxError naming the entry and both sources: one file cannot hold two parts' data under one name."""
    def union(into, more, levels, trail):
        for key, value in more.items():
            if key not in into:
                into[key] = value
            elif levels != 0 and isinstance(value, dict) and isinstance(into[key], dict):
                union(into[key], value, levels - 1, trail + [key])
            elif into[key] != value:
                raise ZmbxError(f"{'/'.join(trail + [key])} differs between {target_name} and {addition_name}")

    union(target["configurations"], addition["configurations"], 1, ["configurations"])   # version, then the entry
    union(target["geometries"], addition["geometries"], 1, ["geometries"])
    union(target["textures"], addition["textures"], -1, ["textures"])                    # dict levels down to images
