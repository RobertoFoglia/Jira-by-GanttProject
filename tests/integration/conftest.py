"""The viewer server on a free local port, with the "Digital signature" stream and the fake Jira."""

import shutil
import threading
from collections.abc import Iterator
from datetime import date
from pathlib import Path

import pytest

from jira_gantt.cli.main import _captured, _print_pull, _print_push_preview, _print_push_result
from jira_gantt.config import Settings
from jira_gantt.jira.client import JiraClient
from jira_gantt.services.pull import pull_stream
from jira_gantt.services.push import PushPreview, apply_push, preview_push
from jira_gantt.services.streams import StreamStore
from jira_gantt.services.targets import Target, resolve_folder, resolve_targets
from jira_gantt.viewer.server import PushPlan, RunOutput, Viewer, make_server, serve
from tests.unit.test_pull import LATER


@pytest.fixture
def opened() -> list[Target]:
    """The files the EDIT button opened in GanttProject (a fake: nothing is started); clear it to close them."""
    return []


@pytest.fixture
def viewer(store: StreamStore, client: JiraClient, settings: Settings, opened: list[Target]) -> Iterator[Viewer]:
    """The same functions the `view` command gives the server: the output is the one the CLI prints."""

    def pull(slug: str, merge: bool) -> str:
        result = pull_stream(slug, client=client, settings=settings, now=LATER, merge=merge)
        return _captured(lambda out: _print_pull(result, out))

    def push_preview(slug: str) -> PushPlan:
        preview = preview_push(slug, client=client, settings=settings, today=date(2026, 10, 29))
        output = _captured(lambda out: _print_push_preview(preview, out))
        return PushPlan(output, len(preview.issues), preview.attention_points, preview)

    def push_apply(preview: object) -> RunOutput:
        assert isinstance(preview, PushPreview)
        result = apply_push(preview, client=client, settings=settings, now=LATER)
        return RunOutput(_captured(lambda out: _print_push_result(result, out)), ok=not result.failed)

    gan = store.latest("digital-signature").gan
    targets = [*resolve_targets(store, ["digital-signature"]), *resolve_targets(store, [str(gan)])]
    viewer = Viewer(
        targets,
        store,
        pull=pull,
        today=lambda: date(2026, 10, 29),
        push_preview=push_preview,
        push_apply=push_apply,
        edit=opened.append,
        open_files=lambda: {target.path.resolve() for target in opened},  # the instances still running
        interval=0.02,
    )
    yield from _running(viewer)


@pytest.fixture
def folder_viewer(store: StreamStore, tmp_path: Path) -> Iterator[Viewer]:
    """A viewer on a folder with two copies of the stream's .gan, `a.gan` and `b.gan`: no pull or push."""
    folder = tmp_path / "plans"
    folder.mkdir()
    for name in ("a.gan", "b.gan"):
        shutil.copyfile(store.latest("digital-signature").gan, folder / name)
    viewer = Viewer(
        resolve_folder(store, folder), store, today=lambda: date(2026, 10, 29), interval=0.02, folder=folder
    )
    yield from _running(viewer)


def _running(viewer: Viewer) -> Iterator[Viewer]:
    server = make_server(viewer, 0)
    thread = threading.Thread(target=serve, args=(viewer, server), daemon=True)
    thread.start()
    yield viewer
    server.shutdown()
    thread.join(5)
