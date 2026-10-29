"""The viewer server for real, on a free local port. Requests go through urllib: respx only fakes Jira (httpx)."""

import json
import threading
import urllib.error
import urllib.request
from collections.abc import Iterator
from datetime import date
from typing import Any

import pytest

from jira_gantt.config import Settings
from jira_gantt.jira.client import JiraClient
from jira_gantt.services.pull import PullResult, pull_stream
from jira_gantt.services.streams import StreamStore
from jira_gantt.services.targets import resolve_targets
from jira_gantt.viewer.server import Viewer, make_server, serve
from tests.unit.test_pull import LATER, edit_by_hand


@pytest.fixture
def viewer(store: StreamStore, client: JiraClient, settings: Settings) -> Iterator[Viewer]:
    def pull(slug: str, merge: bool) -> PullResult:
        return pull_stream(slug, client=client, settings=settings, now=LATER, merge=merge)

    gan = store.latest("digital-signature").gan
    targets = [*resolve_targets(store, ["digital-signature"]), *resolve_targets(store, [str(gan)])]
    viewer = Viewer(targets, store, pull=pull, today=lambda: date(2026, 10, 29), interval=0.02)
    server = make_server(viewer, 0)
    thread = threading.Thread(target=serve, args=(viewer, server), daemon=True)
    thread.start()
    yield viewer
    server.shutdown()
    thread.join(5)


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


def test_only_local_pages_may_call(viewer: Viewer) -> None:
    assert call(viewer, "/api/gantts", Host="evil.example.com")[0] == 403  # DNS rebinding
    assert call(viewer, "/api/gantts/0/pull", data={})[0] == 403  # no token
    foreign = call(viewer, "/api/gantts/0/pull", data={}, **{"X-Viewer-Token": viewer.token, "Origin": "http://evil"})
    assert foreign[0] == 403


def test_pull_from_the_browser(viewer: Viewer, store: StreamStore) -> None:
    status, answer = call(viewer, "/api/gantts/0/pull", data={}, **{"X-Viewer-Token": viewer.token})
    assert status == 200, answer
    assert answer["summary"]["version"] == "v002"
    assert answer["report"].endswith("digital-signature-latest.diff.md")
    assert store.latest_link("digital-signature").resolve() == store.latest("digital-signature").gan.resolve()
    assert call(viewer, "/api/gantts")[1][0]["version"] == "v002"
    assert call(viewer, "/api/gantts/1/pull", data={}, **{"X-Viewer-Token": viewer.token})[0] == 400  # a file


def test_unpushed_changes_stop_the_pull_until_merge(viewer: Viewer, store: StreamStore) -> None:
    edit_by_hand(store.latest("digital-signature").gan, "FD-3", duration="9")
    status, answer = call(viewer, "/api/gantts/0/pull", data={}, **{"X-Viewer-Token": viewer.token})
    assert status == 409 and answer["can_merge"] and any("FD-3" in change for change in answer["changes"])
    status, answer = call(viewer, "/api/gantts/0/pull", data={"merge": True}, **{"X-Viewer-Token": viewer.token})
    assert status == 200 and answer["summary"]["kept_changes"]


def test_a_save_is_announced_at_once(viewer: Viewer, store: StreamStore) -> None:
    request = urllib.request.Request(f"http://127.0.0.1:{viewer.port}/api/events")
    with urllib.request.urlopen(request, timeout=10) as events:  # noqa: S310 - local test server
        assert events.readline() == b": connected\n"
        events.readline()
        edit_by_hand(store.latest("digital-signature").gan, "FD-3", color="#123456")  # GanttProject saves
        lines = [events.readline() for _ in range(2)]
    assert lines[0] == b"event: change\n"
    assert json.loads(lines[1].removeprefix(b"data: "))["index"] in (0, 1)  # the link and the file it points to
