"""Copy the editor modules and the measured part list byte for byte and record their checksums."""
import hashlib
import json
import os
import shutil
import subprocess

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EDITOR = "../260925_Renderbricks/editor/renderbricks_editor"
LIST = "../260925_Renderbricks/_CLAUDE_/ldraw/mb_ldraw/list_for_nicolas"
MODULES = ("zmbx.py", "mb_to_ldraw.py", "ldraw_snap.py", "ldraw_file.py")
TABLES = ("parts.csv", "colours.csv")


def sha256(path):
    with open(path, "rb") as handle:
        return hashlib.sha256(handle.read()).hexdigest()


def main():
    files = {}
    for source, names, target in ((EDITOR, MODULES, "vendor/renderbricks_editor"), (LIST, TABLES, "data")):
        for name in names:
            to = os.path.join(ROOT, "breakbricks", target, name)
            shutil.copyfile(os.path.join(ROOT, source, name), to)
            files[f"{target}/{name}"] = sha256(to)
    commit = subprocess.run(["git", "-C", os.path.join(ROOT, EDITOR), "rev-parse", "HEAD"], check=True,
                            capture_output=True, text=True).stdout.strip()
    with open(os.path.join(ROOT, "breakbricks", "vendor", "VENDORED.json"), "w", encoding="utf-8", newline="\n") as out:
        json.dump({"commit": commit, "source": EDITOR, "list_source": LIST, "files": files}, out, indent=1)
        out.write("\n")
    print(f"{len(files)} files from {commit[:10]}")


if __name__ == "__main__":
    main()
