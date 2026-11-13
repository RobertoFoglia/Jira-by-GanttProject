import json
from datetime import date, datetime
from pathlib import Path

import pytest
from lxml import etree

from jira_gantt.config import Settings
from jira_gantt.jira.client import JiraClient, PlanningFields, PlanningUpdate
from jira_gantt.jira.errors import JiraRequestError
from jira_gantt.services.pull import UnexportedChangesError, pull_stream
from jira_gantt.services.push import apply_push, preview_push
from jira_gantt.services.streams import StreamStore
from tests.conftest import NOW, START_DATE, TARGET_END, TARGET_START, FakeJira
from tests.unit.test_pull import edit_by_hand

LATER = datetime(2026, 10, 23, 9, 0, tzinfo=NOW.tzinfo)


def changes_of(preview_changes: list, key: str) -> dict[str, tuple[str, str]]:  # type: ignore[type-arg]
    return {c.field: (c.jira_value, c.new_value) for c in preview_changes if c.key == key}


def test_preview_writes_nothing_and_skips_closed_issues(
    store: StreamStore, stream_example: FakeJira, client: JiraClient, settings: Settings
) -> None:
    preview = preview_push("digital-signature", client=client, settings=settings)
    assert stream_example.writes == []
    # FD-3: to do, 3 days from Monday 26 (after FD-2); its original estimate (24h) exists on Jira
    assert changes_of(preview.changes, "FD-3") == {
        "Due date": ("-", "2026-10-28"),
        "Target start": ("-", "2026-10-26"),
        "Target end": ("-", "2026-10-28"),
        "Start Date": ("-", "2026-10-26"),
        "Remaining estimate": ("-", "24h"),
    }
    # FD-2 has sub-tasks: dates only, so Jira does not count the estimates twice
    assert "Remaining estimate" not in changes_of(preview.changes, "FD-2")
    assert ("FD-22", "ready: not touched") in preview.skipped
    # FD-4 has no estimate on Jira and still the provisional day: nothing invented on Jira
    assert ("FD-4", "to estimate: provisional duration, plan it in the Gantt first") in preview.skipped


def test_percent_complete_drives_the_remaining_estimate(
    store: StreamStore, stream_example: FakeJira, client: JiraClient, settings: Settings
) -> None:
    edit_by_hand(store.latest("digital-signature").gan, "FD-4", start="2026-10-27", duration="10", complete="30")
    preview = preview_push("digital-signature", client=client, settings=settings)
    fd4 = changes_of(preview.changes, "FD-4")
    assert fd4["Remaining estimate"] == ("-", "56h")  # 10 days, 70% to do, 8h a day
    assert fd4["Original estimate"] == ("-", "80h")  # empty on Jira
    assert fd4["Due date"] == ("-", "2026-11-09")  # 10 working days from Tuesday 27: the last one is Monday 9
    assert fd4["Target start"] == ("-", "2026-10-27")


def test_apply_writes_only_planning_fields_and_lets_the_next_pull_go(
    store: StreamStore, stream_example: FakeJira, client: JiraClient, settings: Settings
) -> None:
    edit_by_hand(store.latest("digital-signature").gan, "FD-4", duration="2")
    preview = preview_push("digital-signature", client=client, settings=settings)
    result = apply_push(preview, client=client, settings=settings, now=LATER)
    assert sorted(result.written) == sorted(preview.issues)
    _, body = next(w for w in stream_example.writes if w[0] == "FD-4")
    assert body == {
        "fields": {
            "duedate": "2026-10-23",
            TARGET_START: "2026-10-22",
            TARGET_END: "2026-10-23",
            START_DATE: "2026-10-22",
            "timetracking": {"remainingEstimate": "16h", "originalEstimate": "16h"},
        }
    }
    assert "push-2026-10-23-v001.md" in result.log
    log = (store.history("digital-signature") / "push-2026-10-23-v001.md").read_text()
    assert Path(result.latest_log).read_text() == log  # the copy to read, in the stream folder
    assert Path(result.latest_log).parent == store.directory("digital-signature")
    assert "| FD-4 | Remaining estimate | - | 16h |  |" in log
    # Jira now has the planning of the .gan: nothing left to write, and the pull does not stop
    assert preview_push("digital-signature", client=client, settings=settings).issues == []
    pull_stream("digital-signature", client=client, settings=settings, now=LATER)


def test_failed_issue_stays_a_change_not_pushed(
    store: StreamStore, stream_example: FakeJira, client: JiraClient, settings: Settings
) -> None:
    edit_by_hand(store.latest("digital-signature").gan, "FD-4", duration="2")
    stream_example.rejected_writes.add("FD-4")
    result = apply_push(
        preview_push("digital-signature", client=client, settings=settings), client=client, settings=settings, now=LATER
    )
    assert [key for key, _ in result.failed] == ["FD-4"]
    with pytest.raises(UnexportedChangesError, match="FD-4: duration 1 → 2"):
        pull_stream("digital-signature", client=client, settings=settings, now=LATER)


@pytest.mark.usefixtures("fake_jira")
def test_unknown_status_category_counts_as_to_do(
    store: StreamStore, stream_example: FakeJira, client: JiraClient, settings: Settings
) -> None:
    stream_example.by_key()["FD-4"]["fields"]["status"] = {
        "id": "99", "name": "Aperto", "statusCategory": {"key": "undefined"}
    }  # fmt: skip
    preview = preview_push("digital-signature", client=client, settings=settings)
    assert ("FD-4", "to estimate: provisional duration, plan it in the Gantt first") in preview.skipped


@pytest.mark.usefixtures("fake_jira")
def test_client_writes_only_planning_fields(client: JiraClient) -> None:
    with pytest.raises(JiraRequestError, match="write not allowed"):
        client.update_planning("FD-1", PlanningUpdate(), PlanningFields())
    with pytest.raises(JiraRequestError, match="not allowed by the project"):
        client._request("PUT", "/rest/api/2/issue/FD-1/transitions", json={})
    with pytest.raises(JiraRequestError, match="not allowed by the project"):
        client._request("DELETE", "/rest/api/2/issue/FD-1")
    assert PlanningUpdate(due_date=date(2026, 1, 2)).is_empty() is False


def test_the_wait_for_the_test_is_not_remaining_work(
    store: StreamStore, stream_example: FakeJira, client: JiraClient, settings: Settings
) -> None:
    """FD-3 developed Thu 22 - Fri 23, in review since Mon 26, test on Tue 3 November for 2 days: 4 days of work."""
    version = store.latest("digital-signature")
    snapshot = json.loads(version.snapshot.read_text(encoding="utf-8"))
    fd3 = next(issue for issue in snapshot["issues"] if issue["key"] == "FD-3")
    fd3.update(status="Under Review", phase="in review", review_since="2026-10-26")
    version.snapshot.write_text(json.dumps(snapshot), encoding="utf-8")
    edit_by_hand(version.gan, "FD-3", start="2026-10-22", duration="10", complete="0")
    tree = etree.parse(str(version.gan), etree.XMLParser(strip_cdata=False))
    ids = {p.get("name"): p.get("id") for p in tree.iter("taskproperty")}
    [task] = tree.xpath("//task[customproperty[@taskproperty-id='tpc0' and @value='FD-3']]")
    for name, value in {"Under review since": "2026-10-26", "Test planned on": "2026-11-03", "Test days": "2"}.items():
        etree.SubElement(task, "customproperty", {"taskproperty-id": ids[name], "value": value})
    tree.write(str(version.gan), xml_declaration=True, encoding="UTF-8")

    fd3_changes = changes_of(preview_push("digital-signature", client=client, settings=settings).changes, "FD-3")
    assert fd3_changes["Remaining estimate"] == ("-", "32h")  # not the 10 days of the bar
    assert fd3_changes["Due date"] == ("-", "2026-11-04")  # the end of the test
