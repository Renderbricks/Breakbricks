"""The update rows: when they appear, what their buttons do, and that nothing here goes online by itself."""
import inspect
import re
from types import SimpleNamespace

import bpy
import layout_trace
import pytest

from breakbricks import bl
from breakbricks.bl import updates

asked = updates.state                           # conftest silences it


@pytest.fixture(autouse=True)
def fresh():
    updates.forget()
    yield
    updates.forget()


def test_versions_are_ordered():
    said = ["0.3.8-alpha", "0.3.8", "0.3.9-alpha", "0.3.9-alpha.2", "0.3.9-alpha.10", "0.3.9-beta", "0.3.9", "0.3.10-alpha",
            "1.0.0"]
    assert sorted(reversed(said), key=updates.order) == said
    assert updates.order("0.3.9+x") == updates.order("0.3.9")


def repo(url="", enabled=True):
    return SimpleNamespace(use_remote_url=bool(url), remote_url=url, enabled=enabled, directory="C:/there")


def known(monkeypatch, version, mine=None, count=1, online=True):
    """state() where Blender knows this version in our repository"""
    updates.forget()
    monkeypatch.setattr(updates, "VERSION", "0.3.9-alpha")
    monkeypatch.setattr(updates, "own_repo", lambda: mine or repo(updates.REPO_URL.upper() + "/"))
    monkeypatch.setattr(updates, "newest", lambda: version)
    monkeypatch.setattr(updates, "bpy", SimpleNamespace(
        app=SimpleNamespace(online_access=online),
        context=SimpleNamespace(window_manager=SimpleNamespace(extensions_updates=count),
                                preferences=bpy.context.preferences)))
    return asked()


def test_only_a_newer_version_is_offered(monkeypatch):
    for version in ("0.3.9", "0.3.10-alpha"):
        assert known(monkeypatch, version) == ("UPDATE", version)
    for version in ("0.3.9-alpha", "0.3.8", "0.3.8-alpha", "abc", None):
        assert known(monkeypatch, version) is None, version
    for more in ({"count": 0}, {"count": -1}, {"online": False}):
        assert known(monkeypatch, "0.3.10", **more) is None


def test_a_copy_from_a_file_is_told_so(monkeypatch):
    monkeypatch.setattr(updates, "find_ours", lambda: None)
    assert known(monkeypatch, None, repo()) == ("NO_REPO", "")
    monkeypatch.setattr(updates, "find_ours", lambda: repo(updates.REPO_URL))
    assert known(monkeypatch, None, repo()) == ("NOT_FROM_REPO", "")
    monkeypatch.setattr(updates, "find_ours", lambda: repo(updates.REPO_URL, enabled=False))
    assert known(monkeypatch, None, repo()) == ("NO_REPO", "")


def rows(monkeypatch, *state):
    monkeypatch.setattr(updates, "state", lambda: state)
    monkeypatch.setattr(updates, "own_repo", lambda: repo(updates.REPO_URL))
    return layout_trace.trace(updates.draw_rows, bpy.context)


def test_the_rows_and_their_buttons(monkeypatch):
    found = rows(monkeypatch, "UPDATE", "0.3.10-alpha")
    assert layout_trace.labels(found) == ["Breakbricks 0.3.10-alpha is available"]
    button = next(e for e in found if e[1] == "operator")
    assert button[2] == ["extensions.package_install"] and button[3]["text"] == "Update"
    assert button[4] == {"repo_index": -1, "repo_directory": "C:/there", "pkg_id": "breakbricks"}
    assert next(e for e in layout_trace.panel_trace() if e[1] == "operator") == button      # above everything else
    assert layout_trace.operators(rows(monkeypatch, "NO_REPO", "")) == ["add_update_repo"]
    assert layout_trace.operators(rows(monkeypatch, "NOT_FROM_REPO", "")) == ["open_extensions"]


def test_the_repository_is_added_once():
    repos = bpy.context.preferences.extensions.repos

    def ours():
        return [one for one in repos if updates.is_ours(one)]
    assert not ours()
    try:
        assert bpy.ops.breakbricks.add_update_repo() == {"FINISHED"}
        ours()[0].enabled = False
        assert bpy.ops.breakbricks.add_update_repo() == {"FINISHED"}
        assert len(ours()) == 1 and ours()[0].enabled and ours()[0].use_sync_on_startup
        assert updates.find_ours().name == "Breakbricks"
    finally:
        for one in ours():
            repos.remove(one)


def test_nothing_here_goes_online():
    assert not re.search(r"urllib|requests|socket|http\.client", inspect.getsource(updates))


def test_a_second_copy_refuses_with_what_to_do(monkeypatch):
    monkeypatch.setattr(bpy.types.BREAKBRICKS_PT_main, "__module__", "bl_ext.other.breakbricks.bl.panel")
    with pytest.raises(RuntimeError, match=r"already enabled from another installation \(bl_ext.other.breakbricks\)"):
        bl.register()
