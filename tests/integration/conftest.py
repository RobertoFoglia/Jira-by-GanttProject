"""The viewer server on a free local port, with the "Digital signature" stream and the fake Jira."""

import threading
from collections.abc import Iterator
from datetime import date

import pytest

from jira_gantt.config import Settings
from jira_gantt.jira.client import JiraClient
from jira_gantt.services.pull import PullResult, pull_stream
from jira_gantt.services.streams import StreamStore
from jira_gantt.services.targets import Target, resolve_targets
from jira_gantt.viewer.server import Viewer, make_server, serve
from tests.unit.test_pull import LATER


@pytest.fixture
def opened() -> list[Target]:
    """The files the EDIT button opened in GanttProject (a fake: nothing is started)."""
    return []


@pytest.fixture
def viewer(store: StreamStore, client: JiraClient, settings: Settings, opened: list[Target]) -> Iterator[Viewer]:
    def pull(slug: str, merge: bool) -> PullResult:
        return pull_stream(slug, client=client, settings=settings, now=LATER, merge=merge)

    gan = store.latest("digital-signature").gan
    targets = [*resolve_targets(store, ["digital-signature"]), *resolve_targets(store, [str(gan)])]
    viewer = Viewer(targets, store, pull=pull, today=lambda: date(2026, 10, 29), edit=opened.append, interval=0.02)
    server = make_server(viewer, 0)
    thread = threading.Thread(target=serve, args=(viewer, server), daemon=True)
    thread.start()
    yield viewer
    server.shutdown()
    thread.join(5)
