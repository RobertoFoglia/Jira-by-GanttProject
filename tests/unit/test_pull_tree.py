"""The tree of the Gantt follows Jira at every pull, without losing what the `.gan` holds; moves made by hand stay and
the push writes them to Jira."""

from datetime import datetime
from pathlib import Path

import pytest
from lxml import etree

from jira_gantt.config import Settings
from jira_gantt.gan import validate
from jira_gantt.gan.reader import read_gan
from jira_gantt.jira.client import JiraClient
from jira_gantt.models.version import VersionRecord
from jira_gantt.services.perimeter import PerimeterEdit, edit_perimeter
from jira_gantt.services.pull import IncompleteReadError, pull_stream
from jira_gantt.services.push import apply_push, preview_push
from jira_gantt.services.streams import StreamStore
from tests.conftest import EPIC_LINK, NOW, FakeJira, raw_issue
from tests.unit.test_pull import LATER, edit_by_hand

SLUG = "digital-signature"
LATER_STILL = datetime(2026, 10, 30, 9, 0, tzinfo=NOW.tzinfo)


def with_second_epic(store: StreamStore, jira: FakeJira, client: JiraClient, settings: Settings) -> None:
    """FD-10 "Archive" with its story FD-11 enters the stream: version v002."""
    jira.add(
        raw_issue("FD-10", "Epic", "Archive"),
        raw_issue("FD-11", "Story", "Archive search", epic="FD-10", original_h=16),
    )
    edit_perimeter(store, SLUG, PerimeterEdit(add_tickets=["FD-10"]), NOW)
    pull_stream(SLUG, client=client, settings=settings, now=LATER)


def move_on_jira(jira: FakeJira, key: str, *, epic: str | None = None, parent: str | None = None) -> None:
    fields = jira.by_key()[key]["fields"]
    if parent is not None:
        fields["parent"] = {"key": parent, "fields": {"issuetype": {"name": "Story", "subtask": False}}}
    else:
        fields[EPIC_LINK] = epic


def move_by_hand(path: Path, key: str, under: str | None) -> None:
    """What the user does in GanttProject: drag a task under another one (or to the top) and save."""
    tree = etree.parse(str(path), etree.XMLParser(strip_cdata=False))

    def find(wanted: str) -> etree._Element:
        found = tree.xpath(f"//task[customproperty[@taskproperty-id='tpc0' and @value='{wanted}']]")
        assert isinstance(found, list) and isinstance(found[0], etree._Element)
        return found[0]

    target = find(under) if under else tree.getroot().find("tasks")
    assert target is not None
    target.append(find(key))
    tree.write(str(path), xml_declaration=True, encoding="UTF-8")


def parent_of(path: Path, key: str) -> str | None:
    return read_gan(path).parent_keys()[key]


def test_an_issue_moved_on_jira_moves_in_the_gantt_with_everything_it_holds(
    store: StreamStore, stream_example: FakeJira, client: JiraClient, settings: Settings
) -> None:
    with_second_epic(store, stream_example, client, settings)
    v002 = store.latest(SLUG)
    edit_by_hand(v002.gan, "FD-3", note="Ask the archive team first")
    before = read_gan(v002.gan).by_key()["FD-3"].element
    move_on_jira(stream_example, "FD-3", epic="FD-10")

    result = pull_stream(SLUG, client=client, settings=settings, now=LATER_STILL)

    gan = read_gan(store.latest(SLUG).gan)
    assert validate(gan.tree) == []
    assert gan.parent_keys()["FD-3"] == "FD-10"
    fd3 = gan.by_key()["FD-3"].element
    assert [fd3.get(a) for a in ("id", "start", "duration")] == [before.get(a) for a in ("id", "start", "duration")]
    assert (fd3.findtext("notes") or "").startswith("Ask the archive team first")
    fd2 = gan.by_key()["FD-2"].element  # FD-2 blocks FD-3: the dependency stays
    assert fd3.get("id") in [d.get("id") for d in fd2.findall("depend")]
    assert ("FD-3", "FD-1", "FD-10") in result.summary.restructured
    assert result.summary.kept_moves == [] and result.summary.removed == []
    assert "## Moved in the tree, as on Jira (1)" in store.latest(SLUG).report.read_text(encoding="utf-8")


def test_a_move_by_hand_stays_and_the_push_writes_the_epic(
    store: StreamStore, stream_example: FakeJira, client: JiraClient, settings: Settings
) -> None:
    with_second_epic(store, stream_example, client, settings)
    v002 = store.latest(SLUG)
    move_by_hand(v002.gan, "FD-3", "FD-10")
    move_by_hand(v002.gan, "FD-21", "FD-3")  # a sub-task under another story: Jira moves it only by hand

    preview = preview_push(SLUG, client=client, settings=settings)
    epic = [c for c in preview.changes if c.key == "FD-3" and c.field == "Epic"]
    assert [(c.jira_value, c.new_value) for c in epic] == [("FD-1", "FD-10")]
    assert ("FD-21", "FD-2", "FD-3") in preview.manual_moves
    assert preview.attention_points >= 2  # always confirmed
    apply_push(preview, client=client, settings=settings, now=LATER_STILL)
    assert stream_example.by_key()["FD-3"]["fields"][EPIC_LINK] == "FD-10"
    assert all(EPIC_LINK not in body["fields"] for key, body in stream_example.writes if key != "FD-3")

    result = pull_stream(SLUG, client=client, settings=settings, now=LATER_STILL)
    v003 = store.latest(SLUG).gan
    assert parent_of(v003, "FD-3") == "FD-10"  # now the same on Jira
    assert parent_of(v003, "FD-21") == "FD-3"  # the .gan wins, reported until moved on Jira
    assert ("FD-21", "FD-3", "FD-2", False) in result.summary.kept_moves


def test_a_move_by_hand_wins_over_a_move_on_jira(
    store: StreamStore, stream_example: FakeJira, client: JiraClient, settings: Settings
) -> None:
    with_second_epic(store, stream_example, client, settings)
    move_by_hand(store.latest(SLUG).gan, "FD-4", "FD-10")
    stream_example.add(raw_issue("FD-20", "Epic", "Reports"))
    edit_perimeter(store, SLUG, PerimeterEdit(add_tickets=["FD-20"]), NOW)
    move_on_jira(stream_example, "FD-4", epic="FD-20")  # meanwhile on Jira, to another epic of the stream

    result = pull_stream(SLUG, client=client, settings=settings, now=LATER_STILL)

    assert parent_of(store.latest(SLUG).gan, "FD-4") == "FD-10"
    assert ("FD-4", "FD-10", "FD-20", True) in result.summary.kept_moves
    epic = [c for c in preview_push(SLUG, client=client, settings=settings).changes if c.field == "Epic"]
    assert [(c.key, c.jira_value, c.new_value, c.changed_on_jira) for c in epic] == [("FD-4", "FD-20", "FD-10", False)]


def test_older_records_without_parents_follow_jira(
    store: StreamStore, stream_example: FakeJira, client: JiraClient, settings: Settings
) -> None:
    """Before this release the Gantt could keep an issue under its old epic: Jira decides, nothing is pushed."""
    with_second_epic(store, stream_example, client, settings)
    v002 = store.latest(SLUG)
    record = VersionRecord.model_validate_json(v002.record.read_bytes())
    v002.record.write_text(record.model_copy(update={"parents": None}).model_dump_json(), encoding="utf-8")
    move_on_jira(stream_example, "FD-3", epic="FD-10")
    move_by_hand(v002.gan, "FD-4", "FD-10")

    assert not [c for c in preview_push(SLUG, client=client, settings=settings).changes if c.field == "Epic"]
    pull_stream(SLUG, client=client, settings=settings, now=LATER_STILL)
    v003 = store.latest(SLUG).gan
    assert (parent_of(v003, "FD-3"), parent_of(v003, "FD-4")) == ("FD-10", "FD-1")


def test_issues_out_of_the_perimeter_leave_with_everything_below_them(
    store: StreamStore, stream_example: FakeJira, client: JiraClient, settings: Settings
) -> None:
    v001 = store.latest(SLUG)
    gan = read_gan(v001.gan)
    # a manual task under FD-2, and a baseline that keeps the ids of the tasks that will leave
    fd2 = gan.by_key()["FD-2"].element
    etree.SubElement(fd2, "task", id="40", name="Talk to legal", meeting="false", start="2026-10-22", duration="1",
                     complete="0", expand="true")  # fmt: skip
    v001.gan.write_bytes(etree.tostring(gan.tree, xml_declaration=True, encoding="UTF-8"))
    old_ids = {t.id for t in read_gan(v001.gan).tasks()}
    stream_example.add(raw_issue("FD-30", "Epic", "Elsewhere"))
    move_on_jira(stream_example, "FD-2", epic="FD-30")  # FD-2 and its sub-tasks leave the stream
    stream_example.add(raw_issue("FD-6", "Story", "New one", epic="FD-1", original_h=8))

    result = pull_stream(SLUG, client=client, settings=settings, now=LATER, merge=True)

    gan = read_gan(store.latest(SLUG).gan)
    assert validate(gan.tree) == []
    assert not {"FD-2", "FD-21", "FD-22"} & set(gan.by_key())
    assert "Talk to legal" not in [t.name for t in gan.tasks()]
    assert ("FD-2", "Contract signing", "moved under FD-30, outside the stream") in result.summary.removed
    assert {"FD-21", "FD-22"} <= {key for key, _, _ in result.summary.removed}
    assert not [d for d in gan.project.iter("depend") if int(d.get("id", "0")) in old_ids - {t.id for t in gan.tasks()}]
    assert int(gan.by_key()["FD-6"].element.get("id", "0")) > max(old_ids)  # never the id of a deleted task
    assert "FD-2" in read_gan(v001.gan).by_key()  # the previous version keeps it
    assert "## Removed from the Gantt (3)" in store.latest(SLUG).report.read_text(encoding="utf-8")


def test_stories_of_an_excluded_epic_stay_without_it(
    store: StreamStore, stream_example: FakeJira, client: JiraClient, settings: Settings
) -> None:
    with_second_epic(store, stream_example, client, settings)
    edit_perimeter(store, SLUG, PerimeterEdit(exclude=["FD-10"]), NOW)

    result = pull_stream(SLUG, client=client, settings=settings, now=LATER_STILL)

    gan = read_gan(store.latest(SLUG).gan)
    assert "FD-10" not in gan.by_key() and gan.parent_keys()["FD-11"] is None
    assert gan.by_key()["FD-11"].parent is not None and gan.by_key()["FD-11"].parent.name == "No epic"
    assert ("FD-10", "Archive", "excluded from the stream") in result.summary.removed


def test_a_child_missing_from_the_read_stops_the_pull(
    store: StreamStore, stream_example: FakeJira, client: JiraClient, settings: Settings
) -> None:
    stream_example.queries['"Epic Link" in (FD-1) ORDER BY Rank ASC'] = ["FD-2", "FD-3"]  # FD-4 not returned

    with pytest.raises(IncompleteReadError, match=r"FD-4 \(under FD-1\)"):
        pull_stream(SLUG, client=client, settings=settings, now=LATER)
    assert len(store.versions(SLUG)) == 1
