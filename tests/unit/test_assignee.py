from datetime import datetime
from pathlib import Path

import pytest

from jira_gantt.config import Settings
from jira_gantt.gan.assignment import assignee_of, set_assignee
from jira_gantt.gan.reader import read_gan
from jira_gantt.jira.client import JiraClient
from jira_gantt.services.pull import UnexportedChangesError, pull_stream
from jira_gantt.services.push import apply_push, preview_push
from jira_gantt.services.streams import StreamStore
from tests.conftest import NOW, FakeJira

LATER = datetime(2026, 10, 23, 9, 0, tzinfo=NOW.tzinfo)


def assign_by_hand(path: Path, key: str, name: str) -> None:
    """What the user does in GanttProject: assign another resource to the task, then save."""
    gan = read_gan(path)
    set_assignee(gan, gan.by_key()[key], name)
    gan.tree.write(str(path), xml_declaration=True, encoding="UTF-8")


def assignee(store: StreamStore, key: str) -> str | None:
    gan = read_gan(store.latest("digital-signature").gan)
    return assignee_of(gan, gan.by_key()[key])


def test_assignee_of_the_gantt_is_pushed(
    store: StreamStore, stream_example: FakeJira, client: JiraClient, settings: Settings
) -> None:
    assign_by_hand(store.latest("digital-signature").gan, "FD-21", "Anna Verdi")
    with pytest.raises(UnexportedChangesError, match="FD-21: assignee Laura Bianchi → Anna Verdi"):
        pull_stream("digital-signature", client=client, settings=settings, now=LATER)

    preview = preview_push("digital-signature", client=client, settings=settings)
    row = next(c for c in preview.changes if c.key == "FD-21" and c.field == "Assignee")
    assert (row.jira_value, row.new_value) == ("Laura Bianchi", "Anna Verdi")
    apply_push(preview, client=client, settings=settings, now=LATER)
    _, body = next(w for w in stream_example.writes if w[0] == "FD-21")
    assert body["fields"]["assignee"] == {"name": "averdi"}  # resolved among the assignable users
    pull_stream("digital-signature", client=client, settings=settings, now=LATER)  # pushed: the pull goes on
    assert assignee(store, "FD-21") == "Anna Verdi"


def test_unknown_or_ambiguous_names_are_not_pushed(
    store: StreamStore, stream_example: FakeJira, client: JiraClient, settings: Settings
) -> None:
    assign_by_hand(store.latest("digital-signature").gan, "FD-21", "Nobody Known")
    assign_by_hand(store.latest("digital-signature").gan, "FD-3", "Mario")  # Mario Rossi or Mario Rossini?
    preview = preview_push("digital-signature", client=client, settings=settings)
    assert ("FD-21", "assignee 'Nobody Known' not found among the users assignable on Jira") in preview.skipped
    assert ("FD-3", "assignee 'Mario' not found among the users assignable on Jira") in preview.skipped
    assert not any(c.field == "Assignee" for c in preview.changes)


def test_a_task_without_resources_never_unassigns(
    store: StreamStore, stream_example: FakeJira, client: JiraClient, settings: Settings
) -> None:
    assign_by_hand(store.latest("digital-signature").gan, "FD-21", None)  # type: ignore[arg-type]
    preview = preview_push("digital-signature", client=client, settings=settings)
    assert not any(c.field == "Assignee" for c in preview.changes)


def test_pull_follows_the_jira_assignee(
    store: StreamStore, stream_example: FakeJira, client: JiraClient, settings: Settings
) -> None:
    stream_example.by_key()["FD-21"]["fields"]["assignee"] = {"name": "averdi", "displayName": "Anna Verdi"}
    stream_example.by_key()["FD-3"]["fields"]["assignee"] = {"name": "mrossi", "displayName": "Mario Rossi"}
    result = pull_stream("digital-signature", client=client, settings=settings, now=LATER)
    assert (assignee(store, "FD-21"), assignee(store, "FD-3")) == ("Anna Verdi", "Mario Rossi")
    assert ("FD-21", "Laura Bianchi", "Anna Verdi") in result.summary.assignee_changes
    assert assignee(store, "FD-2") is None  # a story with sub-tasks has no assignee of its own
