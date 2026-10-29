from pathlib import Path

import pytest

from jira_gantt.models.stream import Perimeter, StreamDefinition
from jira_gantt.services.streams import StreamError, StreamStore
from jira_gantt.services.targets import resolve_targets
from tests.conftest import NOW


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
