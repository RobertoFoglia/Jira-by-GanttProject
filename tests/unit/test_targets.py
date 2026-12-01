from pathlib import Path

import pytest

from jira_gantt.config import Settings
from jira_gantt.jira.client import JiraClient
from jira_gantt.models.stream import Perimeter, StreamDefinition
from jira_gantt.services.pull import pull_stream
from jira_gantt.services.streams import StreamError, StreamStore
from jira_gantt.services.targets import resolve_folder, resolve_targets
from tests.conftest import NOW, requires_symlinks
from tests.unit.test_pull import LATER


@requires_symlinks
def test_a_slug_is_the_latest_link(store: StreamStore) -> None:
    [target] = resolve_targets(store, ["digital-signature"])
    assert target.path == store.latest_link("digital-signature").absolute()
    assert (target.slug, target.version, target.label) == ("digital-signature", "v001", "digital-signature v001")


def test_a_path_is_that_file_without_pull(store: StreamStore) -> None:
    version = store.latest("digital-signature")
    [target] = resolve_targets(store, [str(version.gan)])
    assert (target.path, target.slug, target.version) == (version.gan.absolute(), None, "v001")


def test_no_arguments_means_every_stream_with_versions(store: StreamStore) -> None:
    empty = StreamDefinition(slug="empty", name="Empty", perimeter=Perimeter(tickets=["FD-1"]), created_at=NOW)
    store.create_directory(empty)  # no versions yet: nothing to open
    assert [t.slug for t in resolve_targets(store, [])] == ["digital-signature"]


@requires_symlinks
def test_the_same_file_is_listed_once(store: StreamStore) -> None:
    link = store.latest_link("digital-signature")
    targets = resolve_targets(store, ["digital-signature", str(link), str(link.resolve())])
    assert len(targets) == 1


@pytest.mark.parametrize(
    ("arg", "message"),
    [("unknown", "does not exist"), ("notes.txt/x", "not a GanttProject file"), ("missing.gan", "does not exist")],
)
def test_wrong_arguments(store: StreamStore, arg: str, message: str) -> None:
    with pytest.raises(StreamError, match=message):
        resolve_targets(store, [arg])


def test_no_streams_at_all(tmp_path: Path) -> None:
    with pytest.raises(StreamError, match="no stream"):
        resolve_targets(StreamStore(tmp_path / "streams"), [])


def test_only_the_latest_version_is_editable(store: StreamStore, client: JiraClient, settings: Settings) -> None:
    first = store.latest("digital-signature").gan
    pull_stream("digital-signature", client=client, settings=settings, now=LATER)
    latest = store.latest("digital-signature").gan
    targets = resolve_targets(store, [str(first), str(latest), "digital-signature"])
    assert [t.editable for t in targets] == [False, True]  # the link and the latest file are one target
    outside = first.parent.parent.parent.parent / "mine.gan"
    outside.write_bytes(first.read_bytes())
    assert resolve_targets(store, [str(outside)])[0].editable  # a file of the user, outside the streams


@requires_symlinks
def test_a_folder_is_every_gan_at_its_top_level(store: StreamStore, tmp_path: Path) -> None:
    gan = store.latest("digital-signature").gan.read_bytes()
    folder = tmp_path / "plans"
    (folder / "below").mkdir(parents=True)
    for name in ("b.gan", "a.gan", "below/c.gan"):
        (folder / name).write_bytes(gan)
    (folder / "notes.txt").write_text("x")
    (folder / "a-latest.gan").symlink_to("a.gan")
    targets = resolve_folder(store, folder)
    assert [t.path.name for t in targets] == ["a-latest.gan", "b.gan"]  # the link and its file are one target
    assert all(t.slug is None and t.editable for t in targets)


def test_a_history_folder_is_read_only(store: StreamStore, client: JiraClient, settings: Settings) -> None:
    pull_stream("digital-signature", client=client, settings=settings, now=LATER)
    folder = store.latest("digital-signature").gan.parent
    assert [t.editable for t in resolve_folder(store, folder)] == [False, True]


def test_a_folder_without_gan_files(store: StreamStore, tmp_path: Path) -> None:
    with pytest.raises(StreamError, match="no GanttProject file"):
        resolve_folder(store, tmp_path)
    with pytest.raises(StreamError, match="not a folder"):
        resolve_folder(store, tmp_path / "missing")
