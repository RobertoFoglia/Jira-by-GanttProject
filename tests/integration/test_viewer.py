"""The viewer server for real, on a free local port. Requests go through urllib: respx only fakes Jira (httpx)."""

import json
import shutil
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from jira_gantt.config import Settings
from jira_gantt.jira.client import JiraClient
from jira_gantt.models.stream import Perimeter
from jira_gantt.services.create_stream import CreateStreamRequest, create_stream
from jira_gantt.services.streams import StreamStore
from jira_gantt.services.targets import Target
from jira_gantt.viewer.server import Viewer
from tests.conftest import NOW
from tests.unit.test_pull import edit_by_hand


def call(viewer: Viewer, path: str, *, data: dict[str, Any] | None = None, **headers: str) -> tuple[int, Any]:
    request = urllib.request.Request(
        f"http://127.0.0.1:{viewer.port}{path}",
        data=None if data is None else json.dumps(data).encode(),
        headers={"Content-Type": "application/json", **headers},
        method="GET" if data is None else "POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as response:  # noqa: S310 - local test server
            body = response.read()
            status = response.status
    except urllib.error.HTTPError as error:
        body, status = error.read(), error.code
    try:
        return status, json.loads(body)
    except json.JSONDecodeError:
        return status, body.decode()


def test_page_tabs_and_views(viewer: Viewer) -> None:
    status, page = call(viewer, "/")
    assert status == 200 and viewer.token in page
    status, tabs = call(viewer, "/api/gantts")
    assert [(t["slug"], t["version"], t["can_pull"]) for t in tabs] == [
        ("digital-signature", "v001", True),
        (None, "v001", False),
    ]
    status, view = call(viewer, "/api/gantts/0")
    assert status == 200 and view["title"] == "Digital signature" and view["tasks"]
    assert call(viewer, "/api/gantts/7")[0] == 404
    assert call(viewer, "/api/other")[0] == 404


def test_static_files_of_the_page_only(viewer: Viewer) -> None:
    status, script = call(viewer, "/static/js/app.js")
    assert status == 200 and "import" in script
    assert call(viewer, "/static/viewer.css")[0] == 200
    for path in ("/static/../server.py", "/static/js/../../viewer/server.py", "/static/js/missing.js", "/static/x.py"):
        assert call(viewer, path)[0] == 404, path


def test_only_local_pages_may_call(viewer: Viewer) -> None:
    assert call(viewer, "/api/gantts", Host="evil.example.com")[0] == 403  # DNS rebinding
    assert call(viewer, "/api/gantts/0/pull", data={})[0] == 403  # no token
    foreign = call(viewer, "/api/gantts/0/pull", data={}, **{"X-Viewer-Token": viewer.token, "Origin": "http://evil"})
    assert foreign[0] == 403


def test_pull_from_the_browser(viewer: Viewer, store: StreamStore) -> None:
    status, answer = call(viewer, "/api/gantts/0/pull", data={}, **{"X-Viewer-Token": viewer.token})
    assert status == 200, answer
    assert "v002 built on v001" in answer["output"]  # what the CLI prints
    assert "Check the report:" in answer["output"] and "digital-signature-latest.diff.md" in answer["output"]
    assert store.latest_link("digital-signature").resolve() == store.latest("digital-signature").gan.resolve()
    assert call(viewer, "/api/gantts")[1][0]["version"] == "v002"
    assert call(viewer, "/api/gantts/1/pull", data={}, **{"X-Viewer-Token": viewer.token})[0] == 400  # a file


def test_unpushed_changes_stop_the_pull_until_merge(viewer: Viewer, store: StreamStore) -> None:
    edit_by_hand(store.latest("digital-signature").gan, "FD-3", duration="9")
    status, answer = call(viewer, "/api/gantts/0/pull", data={}, **{"X-Viewer-Token": viewer.token})
    assert status == 409 and answer["can_merge"] and any("FD-3" in change for change in answer["changes"])
    status, answer = call(viewer, "/api/gantts/0/pull", data={"merge": True}, **{"X-Viewer-Token": viewer.token})
    assert status == 200 and "v002 built on v001" in answer["output"]


def test_push_from_the_browser_in_two_steps(viewer: Viewer, store: StreamStore) -> None:
    token = {"X-Viewer-Token": viewer.token}
    assert call(viewer, "/api/gantts/0/push", data={})[0] == 403  # no token
    assert call(viewer, "/api/gantts/0/push", data={"apply": True}, **token)[0] == 409  # no preview yet
    status, preview = call(viewer, "/api/gantts/0/push", data={}, **token)
    assert status == 200 and preview["issues"] > 0 and "Push of v001 to Jira" in preview["output"]
    assert not list(store.history("digital-signature").glob("push-*"))  # the preview writes nothing
    status, done = call(viewer, "/api/gantts/0/push", data={"apply": True}, **token)
    assert status == 200 and done["ok"] and "Check the push log:" in done["output"]
    assert list(store.history("digital-signature").glob("push-*.md"))
    assert call(viewer, "/api/gantts/0/push", data={"apply": True}, **token)[0] == 409  # a preview is applied once
    assert call(viewer, "/api/gantts/1/push", data={}, **token)[0] == 400  # a file, not a stream


def test_a_preview_is_not_applied_after_a_save(viewer: Viewer, store: StreamStore) -> None:
    token = {"X-Viewer-Token": viewer.token}
    assert call(viewer, "/api/gantts/0/push", data={}, **token)[0] == 200
    edit_by_hand(store.latest("digital-signature").gan, "FD-3", duration="7")  # saved in GanttProject meanwhile
    status, answer = call(viewer, "/api/gantts/0/push", data={"apply": True}, **token)
    assert status == 409 and "changed after the preview" in answer["error"]


def test_a_save_is_announced_at_once(viewer: Viewer, store: StreamStore) -> None:
    request = urllib.request.Request(f"http://127.0.0.1:{viewer.port}/api/events")
    with urllib.request.urlopen(request, timeout=10) as events:  # noqa: S310 - local test server
        assert events.readline() == b": connected\n"
        events.readline()
        edit_by_hand(store.latest("digital-signature").gan, "FD-3", color="#123456")  # GanttProject saves
        lines = [events.readline() for _ in range(2)]
    assert lines[0] == b"event: change\n"
    assert json.loads(lines[1].removeprefix(b"data: "))["index"] in (0, 1)  # the link and the file it points to


def test_edit_opens_the_latest_file_once_per_click(viewer: Viewer, store: StreamStore, opened: list[Target]) -> None:
    token = {"X-Viewer-Token": viewer.token}
    assert call(viewer, "/api/gantts/0/edit", data={})[0] == 403  # no token
    status, answer = call(viewer, "/api/gantts/0/edit", data={}, **token)
    assert status == 200 and [t.path for t in opened] == [store.latest_link("digital-signature").absolute()]
    status, answer = call(viewer, "/api/gantts/0/edit", data={}, **token)
    assert status == 409 and answer["can_repeat"] and "already open" in answer["error"]
    assert call(viewer, "/api/gantts/0/edit", data={"again": True}, **token)[0] == 200
    assert len(opened) == 2


def test_edit_after_ganttproject_was_closed_asks_nothing(viewer: Viewer, opened: list[Target]) -> None:
    token = {"X-Viewer-Token": viewer.token}
    assert call(viewer, "/api/gantts/0/edit", data={}, **token)[0] == 200
    opened.clear()  # GanttProject closed
    assert call(viewer, "/api/gantts/0/edit", data={}, **token)[0] == 200


def test_edit_never_opens_an_older_version(viewer: Viewer, store: StreamStore, opened: list[Target]) -> None:
    viewer.targets[1] = Target(store.latest("digital-signature").gan, "v001", editable=False)
    status, answer = call(viewer, "/api/gantts/1/edit", data={}, **{"X-Viewer-Token": viewer.token})
    assert status == 400 and "never changed" in answer["error"] and opened == []
    assert call(viewer, "/api/gantts")[1][1]["editable"] is False


def test_columns_are_saved_in_the_latest_version(viewer: Viewer, store: StreamStore) -> None:
    token = {"X-Viewer-Token": viewer.token}
    columns = [{"id": "tpc2", "width": 120}, {"id": "tpd3", "width": 300}]
    loaded = call(viewer, "/api/gantts/0")[1]["revision"]
    assert call(viewer, "/api/gantts/0/columns", data={"revision": loaded, "columns": columns})[0] == 403
    status, answer = call(viewer, "/api/gantts/0/columns", data={"revision": loaded, "columns": columns}, **token)
    assert status == 200 and answer["revision"] != loaded and answer["open_in_ganttproject"] is False
    shown = [c["name"] for c in call(viewer, "/api/gantts/0")[1]["columns"] if c["visible"]]
    assert shown == ["Status", "Name"]
    stale = call(viewer, "/api/gantts/0/columns", data={"revision": loaded, "columns": columns}, **token)
    assert stale[0] == 409 and "reload" in stale[1]["error"]
    bad = call(
        viewer, "/api/gantts/0/columns", data={"revision": answer["revision"], "columns": [{"id": "x"}]}, **token
    )
    assert bad[0] == 400


def test_columns_of_an_older_version_are_not_saved(viewer: Viewer, store: StreamStore) -> None:
    viewer.targets[1] = Target(store.latest("digital-signature").gan, "v001", editable=False)
    loaded = call(viewer, "/api/gantts/1")[1]["revision"]
    data = {"revision": loaded, "columns": [{"id": "tpd3", "width": 300}]}
    status, answer = call(viewer, "/api/gantts/1/columns", data=data, **{"X-Viewer-Token": viewer.token})
    assert status == 400 and "never changed" in answer["error"]


def test_a_baseline_is_deleted_from_the_latest_version(viewer: Viewer, store: StreamStore) -> None:
    token = {"X-Viewer-Token": viewer.token}
    view = call(viewer, "/api/gantts/0")[1]
    assert [b["name"] for b in view["baselines"]] == ["Stream created", "Week 2026-W43"]
    data = {"revision": view["revision"], "name": "Week 2026-W43"}
    assert call(viewer, "/api/gantts/0/delete-baseline", data=data)[0] == 403
    status, answer = call(viewer, "/api/gantts/0/delete-baseline", data=data, **token)
    assert status == 200 and answer["revision"] != view["revision"]
    assert [b["name"] for b in call(viewer, "/api/gantts/0")[1]["baselines"]] == ["Stream created"]
    assert call(viewer, "/api/gantts/0/delete-baseline", data=data, **token)[0] == 409  # read before the change
    data = {"revision": answer["revision"], "name": "Stream created"}
    status, answer = call(viewer, "/api/gantts/0/delete-baseline", data=data, **token)
    assert status == 400 and "never deleted" in answer["error"]
    viewer.targets[1] = Target(store.latest("digital-signature").gan, "v001", editable=False)
    data = {"revision": call(viewer, "/api/gantts/1")[1]["revision"], "name": "Week 2026-W43"}
    assert call(viewer, "/api/gantts/1/delete-baseline", data=data, **token)[0] == 400  # history is never changed


def second_stream(client: JiraClient, settings: Settings) -> None:
    """Another stream in the same folder, not open in the viewer."""
    request = CreateStreamRequest(name="Archive migration", perimeter=Perimeter(tickets=["FD-1"]))
    create_stream(request, client=client, settings=settings, now=NOW)


def test_the_global_tab_shows_every_tab(viewer: Viewer) -> None:
    status, view = call(viewer, "/api/gantts/all")
    assert status == 200 and view["title"] == "All streams" and view["schedule"] == "2 streams"
    assert [t["name"] for t in view["tasks"] if t["kind"] == "stream"] == ["Digital signature", "Digital signature"]


def test_open_adds_a_stream_as_a_new_tab(viewer: Viewer, client: JiraClient, settings: Settings) -> None:
    second_stream(client, settings)
    token = {"X-Viewer-Token": viewer.token}
    status, streams = call(viewer, "/api/streams")
    assert [(s["slug"], s["name"], s["version"], s["open"]) for s in streams] == [
        ("archive-migration", "Archive migration", "v001", False),
        ("digital-signature", "Digital signature", "v001", True),
    ]
    assert call(viewer, "/api/open", data={"slug": "archive-migration"})[0] == 403  # no token
    request = urllib.request.Request(f"http://127.0.0.1:{viewer.port}/api/events")
    with urllib.request.urlopen(request, timeout=10) as events:  # noqa: S310 - local test server
        assert events.readline() == b": connected\n"
        events.readline()
        status, answer = call(viewer, "/api/open", data={"slug": "archive-migration"}, **token)
        assert (status, answer) == (200, {"index": 2})
        lines = [events.readline() for _ in range(2)]
    assert lines[0] == b"event: change\n" and json.loads(lines[1].removeprefix(b"data: "))["index"] == 2
    assert [t["slug"] for t in call(viewer, "/api/gantts")[1]][-1] == "archive-migration"
    assert call(viewer, "/api/gantts/2")[1]["title"] == "Archive migration"
    assert call(viewer, "/api/gantts/all")[1]["schedule"] == "3 streams"
    assert call(viewer, "/api/streams")[1][0]["open"] is True
    status, again = call(viewer, "/api/open", data={"slug": "archive-migration"}, **token)
    assert (status, again["index"]) == (409, 2)
    assert call(viewer, "/api/open", data={"slug": "missing"}, **token)[0] == 404
    assert call(viewer, "/api/open", data={"slug": "../x.gan"}, **token)[0] == 400


def test_close_hides_a_tab_and_open_shows_it_again(viewer: Viewer) -> None:
    token = {"X-Viewer-Token": viewer.token}
    assert call(viewer, "/api/gantts/0/close", data={})[0] == 403  # no token
    assert call(viewer, "/api/gantts/0/close", data={}, **token) == (200, {"closed": 0})
    assert [t["index"] for t in call(viewer, "/api/gantts")[1]] == [1]  # the others keep their index
    assert call(viewer, "/api/gantts/0")[0] == 404
    assert call(viewer, "/api/gantts/all")[1]["schedule"] == "1 stream"
    assert call(viewer, "/api/streams")[1][0]["open"] is False
    status, answer = call(viewer, "/api/gantts/1/close", data={}, **token)
    assert (status, answer["error"]) == (409, "the last tab stays open")
    assert call(viewer, "/api/open", data={"slug": "digital-signature"}, **token) == (200, {"index": 0})
    assert [t["index"] for t in call(viewer, "/api/gantts")[1]] == [0, 1]


def test_a_folder_viewer_shows_its_files_without_pull_or_push(folder_viewer: Viewer) -> None:
    token = {"X-Viewer-Token": folder_viewer.token}
    tabs = call(folder_viewer, "/api/gantts")[1]
    assert [(Path(t["file"]).name, t["can_pull"], t["can_push"]) for t in tabs] == [
        ("a.gan", False, False),
        ("b.gan", False, False),
    ]
    status, info = call(folder_viewer, "/api/info")
    assert status == 200 and info["app"] == "jira-gantt-viewer" and info["port"] == folder_viewer.port
    assert info["folder"] == str(folder_viewer.folder.resolve()) and len(info["files"]) == 2  # type: ignore[union-attr]
    assert call(folder_viewer, "/api/gantts/0/pull", data={}, **token)[0] == 400
    assert call(folder_viewer, "/api/gantts/0/push", data={}, **token)[0] == 501
    files = call(folder_viewer, "/api/streams")[1]  # Open lists the files of the folder
    assert [(f["slug"], f["open"]) for f in files] == [("a.gan", True), ("b.gan", True)]
    assert call(folder_viewer, "/api/gantts/1/close", data={}, **token)[0] == 200
    assert [f["open"] for f in call(folder_viewer, "/api/streams")[1]] == [True, False]
    assert call(folder_viewer, "/api/open", data={"slug": "b.gan"}, **token)[1] == {"index": 1}  # the same tab again
    for wrong in ("digital-signature", "../b.gan", "..\\b.gan", ""):
        assert call(folder_viewer, "/api/open", data={"slug": wrong}, **token)[0] == 400, wrong
    assert call(folder_viewer, "/api/open", data={"slug": "missing.gan"}, **token)[0] == 404


def test_a_new_file_in_the_folder_becomes_a_tab(folder_viewer: Viewer) -> None:
    assert folder_viewer.folder is not None
    shutil.copyfile(folder_viewer.folder / "a.gan", folder_viewer.folder / "c.gan")
    deadline = time.monotonic() + 5
    while len(call(folder_viewer, "/api/gantts")[1]) < 3 and time.monotonic() < deadline:
        time.sleep(0.05)
    assert [Path(t["file"]).name for t in call(folder_viewer, "/api/gantts")[1]] == ["a.gan", "b.gan", "c.gan"]


def test_a_stream_viewer_says_who_it_is(viewer: Viewer) -> None:
    info = call(viewer, "/api/info")[1]
    assert info["folder"] is None and len(info["files"]) == 1  # the link and its file are one target
