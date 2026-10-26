from pathlib import Path

import pytest

from jira_gantt.models.stream import Perimeter, StreamDefinition
from jira_gantt.services.perimeter import PerimeterEdit, edit_perimeter
from jira_gantt.services.streams import StreamError, StreamStore
from tests.conftest import NOW


@pytest.fixture
def store(tmp_path: Path) -> StreamStore:
    store = StreamStore(tmp_path / "streams")
    store.create_directory(
        StreamDefinition(slug="sig", name="Signature", perimeter=Perimeter(tickets=["FD-1"]), created_at=NOW)
    )
    return store


def test_add_remove_exclude_and_history(store: StreamStore) -> None:
    edit_perimeter(store, "sig", PerimeterEdit(add_tickets=["fd-2"], add_jqls=["labels = sig"]), NOW)
    edit_perimeter(store, "sig", PerimeterEdit(remove_tickets=["FD-1"], exclude=["FD-9"]), NOW)
    definition = store.load("sig")
    assert definition.perimeter.tickets == ["FD-2"]
    assert definition.perimeter.jqls == ["labels = sig"]
    assert definition.perimeter.exclude == ["FD-9"]
    assert [c.change for c in definition.perimeter_history] == [
        "added ticket FD-2",
        "added JQL labels = sig",
        "removed ticket FD-1",
        "excluded FD-9",
    ]
    text = (store.directory("sig") / "stream.toml").read_text()
    assert '{ at = 2026-10-22 10:30:00+02:00, change = "excluded FD-9" }' in text
    assert not list(store.directory("sig").glob("*.tmp"))


def test_errors(store: StreamStore) -> None:
    with pytest.raises(StreamError, match="not in the perimeter"):
        edit_perimeter(store, "sig", PerimeterEdit(remove_tickets=["FD-7"]), NOW)
    with pytest.raises(StreamError, match="nothing to change"):
        edit_perimeter(store, "sig", PerimeterEdit(add_tickets=["FD-1"]), NOW)
    with pytest.raises(ValueError, match="at least one ticket or one JQL"):
        edit_perimeter(store, "sig", PerimeterEdit(remove_tickets=["FD-1"]), NOW)
    with pytest.raises(StreamError, match="is not excluded"):
        edit_perimeter(store, "sig", PerimeterEdit(include=["FD-1"]), NOW)
