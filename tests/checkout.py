"""The main checkout. A worktree has no .venv, no _CLAUDE_ and no sister projects beside it: they are looked for there."""
import os
import subprocess

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main_checkout():
    """ROOT itself in the main checkout and outside of git"""
    try:
        found = subprocess.run(["git", "-C", ROOT, "rev-parse", "--path-format=absolute", "--git-common-dir"], check=True,
                               capture_output=True, text=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.CalledProcessError):
        return ROOT
    return os.path.normpath(os.path.dirname(found.stdout.strip()))
