import json
from datetime import date, datetime
from pathlib import Path

import pytest
from lxml import etree

from jira_gantt.config import Settings
from jira_gantt.gan import validate
from jira_gantt.gan.colors import BarStatus
from jira_gantt.gan.reader import GanFile, read_gan
from jira_gantt.jira.client import JiraClient
from jira_gantt.services.pull import UnexportedChangesError, pull_stream
from jira_gantt.services.streams import StreamStore
from jira_gantt.services.targets import resolve_targets
from jira_gantt.services.versions import list_versions, rollback
from jira_gantt.services.view import gantt_view
from tests.conftest import NOW, FakeJira, raw_issue

LATER = datetime(2026, 10, 29, 9, 0, tzinfo=NOW.tzinfo)  # a week later, Thursday


def edit_by_hand(path: Path, key: str, **attributes: str) -> None:
    """What the user does in GanttProject: change a task and save the same file."""
    tree = etree.parse(str(path), etree.XMLParser(strip_cdata=False))
    found = tree.xpath(f"//task[customproperty[@taskproperty-id='tpc0' and @value='{key}']]")
    assert isinstance(found, list)
    task = found[0]
    assert isinstance(task, etree._Element)
    note = attributes.pop("note", None)
    for name, value in attributes.items():
        task.set(name, value)
    if note is not None:
        element = etree.Element("notes")
        element.text = etree.CDATA(note)
        task.insert(0, element)
    tree.write(str(path), xml_declaration=True, encoding="UTF-8")


def task(gan: GanFile, key: str) -> etree._Element:
    return gan.by_key()[key].element


def week_of_work(jira: FakeJira) -> None:
    """On Jira: FD-3 renamed and started, FD-4 deleted, FD-5 new, FD-22 released."""
    issues = jira.by_key()
    jira.issues.remove(issues["FD-3"])
    jira.issues.remove(issues["FD-4"])
    jira.issues.remove(issues["FD-22"])
    jira.add(
        raw_issue(
            "FD-3",
            "Story",
            "Archive of signed contracts",
            epic="FD-1",
            status="In Progress",
            remaining_h=16,
            history=[("2026-10-27", "In Progress")],
        ),
        raw_issue("FD-5", "Story", "Signature audit log", epic="FD-1", remaining_h=8, assignee="Anna Verdi"),
        raw_issue(
            "FD-22",
            "Sub-task",
            "Integration tests",
            parent="FD-2",
            status="Released",
            spent_h=8,
            resolved="2026-10-28",
            history=[("2026-10-19", "In Progress"), ("2026-10-20", "Approved"), ("2026-10-28", "Released")],
        ),
    )


def test_pull_adds_a_version_and_follows_jira(
    store: StreamStore, stream_example: FakeJira, client: JiraClient, settings: Settings
) -> None:
    v001 = store.latest("digital-signature")
    edit_by_hand(v001.gan, "FD-3", note="Ask the archive team first")
    before = v001.gan.read_bytes()
    week_of_work(stream_example)

    result = pull_stream("digital-signature", client=client, settings=settings, now=LATER)

    assert v001.gan.read_bytes() == before  # the latest version is never touched
    v002 = store.latest("digital-signature")
    assert (v002.label, result.summary.previous) == ("v002", "v001")
    gan = read_gan(v002.gan)
    assert validate(gan.tree) == []
    # matched by Jira ID: the name follows Jira, the user's note stays, ids are stable
    fd3 = task(gan, "FD-3")
    assert fd3.get("name") == "Archive of signed contracts"
    assert (fd3.findtext("notes") or "").startswith("Ask the archive team first")
    assert fd3.get("id") == read_gan(v001.gan).by_key()["FD-3"].element.get("id")
    # facts from Jira: FD-3 started on 27/10, FD-22 ends when approved (20/10), not when released (28/10)
    assert fd3.get("start") == "2026-10-27"
    assert task(gan, "FD-22").get("start") == "2026-10-19"
    assert task(gan, "FD-22").get("duration") == "2"
    # new issue under its epic, with a fresh id and its resource
    fd5 = task(gan, "FD-5")
    assert fd5.getparent() is task(gan, "FD-1")
    assert int(fd5.get("id", "0")) >= 6
    assert "Anna Verdi" in [r.get("name") for r in gan.project.iter("resource")]
    # gone from Jira: deleted from the new version, kept in the previous one
    assert ("FD-4", "Notifications & alerts <email>", "no longer in Jira") in result.summary.removed
    assert "FD-4" not in gan.by_key() and "FD-4" in read_gan(v001.gan).by_key()
    # the dates before the pull, as a baseline
    assert "Before pull 2026-10-29 09:00" in gan.baselines()
    assert "Stream created" in gan.baselines()
    assert result.summary.week_baseline == "Week 2026-W44"  # first pull of the week
    summary = result.summary
    assert ("FD-5", "Signature audit log") in summary.added
    assert ("FD-3", "Signed contracts archive", "Archive of signed contracts") in summary.renamed
    assert ("FD-3", "To Do", "In Progress") in summary.status_changes
    report = v002.report.read_text(encoding="utf-8")
    assert "## New issues (1)" in report
    assert 'FD-3: "Signed contracts archive" → "Archive of signed contracts"' in report
    assert v002.record.exists()


def test_unexported_changes_stop_the_pull_unless_merged(
    store: StreamStore, stream_example: FakeJira, client: JiraClient, settings: Settings
) -> None:
    v001 = store.latest("digital-signature")
    edit_by_hand(v001.gan, "FD-4", duration="5", complete="40")
    with pytest.raises(UnexportedChangesError, match="FD-4: duration 1 → 5"):
        pull_stream("digital-signature", client=client, settings=settings, now=LATER)
    assert len(store.versions("digital-signature")) == 1

    result = pull_stream("digital-signature", client=client, settings=settings, now=LATER, merge=True)
    gan = read_gan(store.latest("digital-signature").gan)
    assert (task(gan, "FD-4").get("duration"), task(gan, "FD-4").get("complete")) == ("5", "40")
    assert "FD-4: duration 1 → 5" in result.summary.kept_changes


def test_to_do_dates_stay_and_divergences_are_reported(
    store: StreamStore, stream_example: FakeJira, client: JiraClient, settings: Settings
) -> None:
    fd4 = stream_example.by_key()["FD-4"]
    fd4["fields"]["timeestimate"] = 3 * 8 * 3600
    fd4["fields"]["duedate"] = "2026-11-02"
    result = pull_stream("digital-signature", client=client, settings=settings, now=LATER)
    gan = read_gan(store.latest("digital-signature").gan)
    assert (task(gan, "FD-4").get("start"), task(gan, "FD-4").get("duration")) == ("2026-10-22", "1")
    assert ("FD-4", "Jira estimate 3 days, Gantt 1 days") in result.summary.divergences
    assert ("FD-4", "Jira due date 2026-11-02, Gantt end 2026-10-22") in result.summary.divergences


def test_colors_chosen_by_hand_stay(
    store: StreamStore, stream_example: FakeJira, client: JiraClient, settings: Settings
) -> None:
    edit_by_hand(store.latest("digital-signature").gan, "FD-3", color="#123456")
    pull_stream("digital-signature", client=client, settings=settings, now=LATER)
    gan = read_gan(store.latest("digital-signature").gan)
    assert task(gan, "FD-3").get("color") == "#123456"


def test_versions_and_rollback(
    store: StreamStore, stream_example: FakeJira, client: JiraClient, settings: Settings
) -> None:
    pull_stream("digital-signature", client=client, settings=settings, now=LATER)
    result = rollback(store, "digital-signature", "v001", LATER)
    target = result.version
    assert target.label == "v003"
    assert result.latest.resolve() == target.gan.resolve()
    assert target.gan.read_bytes() == store.version("digital-signature", "v001").gan.read_bytes()
    infos = list_versions(store, "digital-signature")
    assert [(i.label, i.origin, i.source) for i in infos] == [
        ("v001", "create", ""),
        ("v002", "pull", "v001"),
        ("v003", "rollback", "v001"),
    ]
    assert infos[1].baselines == ["Stream created", "Week 2026-W43", "Before pull 2026-10-29 09:00", "Week 2026-W44"]
    assert infos[0].day == date(2026, 10, 22)


def test_older_italian_columns_are_renamed_with_the_same_ids(
    store: StreamStore, stream_example: FakeJira, client: JiraClient, settings: Settings
) -> None:
    path = store.latest("digital-signature").gan
    text = path.read_text(encoding="utf-8")
    path.write_text(text.replace('name="Jira ID"', 'name="Chiave Jira"').replace('name="Status"', 'name="Stato"'))
    pull_stream("digital-signature", client=client, settings=settings, now=LATER)
    gan = read_gan(store.latest("digital-signature").gan)
    names = {p.get("id"): p.get("name") for p in gan.project.iter("taskproperty") if p.get("type") == "custom"}
    assert (names["tpc0"], names["tpc2"]) == ("Jira ID", "Status")
    assert task(gan, "FD-3") is not None  # still matched through the renamed column


def test_flag_appears_in_the_note_and_disappears_when_removed(
    store: StreamStore, stream_example: FakeJira, client: JiraClient, settings: Settings
) -> None:
    edit_by_hand(store.latest("digital-signature").gan, "FD-3", note="Customer call on Monday")
    fd3 = stream_example.by_key()["FD-3"]
    stream_example.issues.remove(fd3)
    stream_example.add(
        raw_issue(
            "FD-3",
            "Story",
            "Signed contracts archive",
            epic="FD-1",
            original_h=24,
            flag="Impedimento",
            flag_at="2026-10-27",
            flag_comment="Storage not available",
        )
    )
    flagged = pull_stream("digital-signature", client=client, settings=settings, now=LATER)
    gan = read_gan(store.latest("digital-signature").gan)
    note = task(gan, "FD-3").findtext("notes") or ""
    assert note.startswith("Customer call on Monday")
    assert "Flagged (Impedimento) since 2026-10-27: Storage not available" in note
    assert flagged.summary.flags_added[0][0] == "FD-3"
    assert [key for key, _, _ in flagged.summary.flagged] == ["FD-3"]
    assert (BarStatus.BLOCKED.value, "FD-3") not in [(st, key) for st, key, _ in flagged.summary.red]  # not blocked
    assert "## Flagged (1)" in store.latest("digital-signature").report.read_text(encoding="utf-8")
    [target] = resolve_targets(store, ["digital-signature"])
    view = {t.key: t for t in gantt_view(target, LATER.date()).tasks}
    assert view["FD-3"].flag.startswith("Flagged (Impedimento)") and view["FD-3"].name == "Signed contracts archive"

    stream_example.issues.remove(stream_example.by_key()["FD-3"])
    stream_example.add(fd3)
    removed = pull_stream("digital-signature", client=client, settings=settings, now=LATER)
    note = task(read_gan(store.latest("digital-signature").gan), "FD-3").findtext("notes") or ""
    assert "Flagged" not in note
    assert note.startswith("Customer call on Monday")
    assert removed.summary.flags_removed == ["FD-3"] and removed.summary.flagged == []
    view = {t.key: t for t in gantt_view(target, LATER.date()).tasks}
    assert view["FD-3"].flag == ""  # the red flag before the name goes away with the flag


def test_suspension_becomes_segments_with_stable_ids(
    store: StreamStore, stream_example: FakeJira, client: JiraClient, settings: Settings
) -> None:
    stream_example.issues.remove(stream_example.by_key()["FD-3"])
    stream_example.add(
        raw_issue(
            "FD-3",
            "Story",
            "Signed contracts archive",
            epic="FD-1",
            status="In Progress",
            remaining_h=16,
            history=[("2026-10-19", "In Progress"), ("2026-10-21", "Suspended"), ("2026-10-26", "In Progress")],
        )
    )
    pull_stream("digital-signature", client=client, settings=settings, now=LATER)
    gan = read_gan(store.latest("digital-signature").gan)
    assert validate(gan.tree) == []
    fd3 = gan.by_key()["FD-3"]
    parts = [(p.name, p.start.isoformat(), p.duration) for p in fd3.children]
    assert parts == [("FD-3 part 1", "2026-10-19", 2), ("FD-3 part 2", "2026-10-26", 5)]
    assert "Suspended 2026-10-21 → 2026-10-26" in (fd3.element.findtext("notes") or "")
    ids = [p.id for p in fd3.children]

    pull_stream("digital-signature", client=client, settings=settings, now=LATER)
    again = read_gan(store.latest("digital-signature").gan).by_key()["FD-3"]
    assert [p.id for p in again.children] == ids  # the parts keep their ids across pulls


def started_on_jira(stream_example: FakeJira, day: str) -> None:
    """FD-3 started on Jira on that day: its dates follow Jira, so the next pull moves them."""
    stream_example.issues.remove(stream_example.by_key()["FD-3"])
    issue = raw_issue("FD-3", "Story", "Signed contracts archive", epic="FD-1", status="In Progress", remaining_h=16,
                      history=[(day, "In Progress")])  # fmt: skip
    stream_example.add(issue)


def test_weekly_baseline_only_at_the_first_pull_of_the_week(
    store: StreamStore, stream_example: FakeJira, client: JiraClient, settings: Settings
) -> None:
    first = pull_stream("digital-signature", client=client, settings=settings, now=LATER)
    started_on_jira(stream_example, "2026-10-27")
    second = pull_stream("digital-signature", client=client, settings=settings, now=LATER.replace(hour=11))
    assert (first.summary.week_baseline, second.summary.week_baseline) == ("Week 2026-W44", "")
    names = read_gan(store.latest("digital-signature").gan).baselines()
    assert names.count("Week 2026-W44") == 1
    assert (first.summary.baseline, second.summary.baseline) == (
        "Before pull 2026-10-29 09:00",
        "Before pull 2026-10-29 11:00",
    )


def test_a_pull_that_moves_no_date_adds_no_baseline(
    store: StreamStore, stream_example: FakeJira, client: JiraClient, settings: Settings
) -> None:
    pull_stream("digital-signature", client=client, settings=settings, now=LATER)
    before = read_gan(store.latest("digital-signature").gan).baselines()
    same = pull_stream("digital-signature", client=client, settings=settings, now=LATER.replace(hour=11))
    assert same.summary.baseline == ""
    assert read_gan(store.latest("digital-signature").gan).baselines() == before
    assert "none added, no date changed" in store.latest("digital-signature").report.read_text(encoding="utf-8")


def test_baselines_of_older_versions_get_the_time_of_their_pull(
    store: StreamStore, stream_example: FakeJira, client: JiraClient, settings: Settings
) -> None:
    pull_stream("digital-signature", client=client, settings=settings, now=LATER)
    started_on_jira(stream_example, "2026-10-27")
    second = pull_stream("digital-signature", client=client, settings=settings, now=LATER.replace(hour=11, minute=5))
    path = second.gan.gan  # as an older version wrote them
    text = path.read_text().replace("Before pull 2026-10-29 09:00", "Before pull 2026-10-29")
    path.write_text(text.replace("Before pull 2026-10-29 11:05", "Before pull 2026-10-29 (2)"))
    assert "Before pull 2026-10-29 (2)" in read_gan(path).baselines()
    started_on_jira(stream_example, "2026-10-28")
    pull_stream("digital-signature", client=client, settings=settings, now=LATER.replace(hour=15, minute=30))
    names = read_gan(store.latest("digital-signature").gan).baselines()
    assert [n for n in names if n.startswith("Before pull")] == [
        "Before pull 2026-10-29 09:00",
        "Before pull 2026-10-29 11:05",
        "Before pull 2026-10-29 15:30",
    ]


def test_people_of_the_projects_become_resources(
    store: StreamStore, stream_example: FakeJira, client: JiraClient, settings: Settings
) -> None:
    import json

    v001 = store.latest("digital-signature")
    names = [r.get("name") for r in read_gan(v001.gan).project.iter("resource")]
    assert names == ["Anna Verdi", "Laura Bianchi", "Mario Rossi", "Mario Rossini"]
    snapshot = json.loads(v001.snapshot.read_text())
    assert {"name": "averdi", "display_name": "Anna Verdi"} in snapshot["users"]
    assert "emailAddress" not in v001.snapshot.read_text()

    text = v001.gan.read_text(encoding="utf-8")  # a resource deleted by hand in GanttProject comes back
    v001.gan.write_text(
        text.replace('<resource id="3" name="Mario Rossini" function="Default:1" contacts="" phone=""/>', "")
    )
    result = pull_stream("digital-signature", client=client, settings=settings, now=LATER)
    assert result.summary.resources_added == ["Mario Rossini"]
    assert "## New resources (1)" in store.latest("digital-signature").report.read_text(encoding="utf-8")


def view_columns(path: Path) -> list[str]:
    return [f.get("id", "") for f in etree.parse(str(path)).getroot().findall("view[@id='gantt-chart']/field")]


def test_the_resources_column_is_added_once(
    store: StreamStore, stream_example: FakeJira, client: JiraClient, settings: Settings
) -> None:
    created = store.latest("digital-signature")
    assert "tpd13" in view_columns(created.gan)  # a new stream has it
    # a version written before the column existed: no column, no record of it
    text = created.gan.read_text().replace('<field id="tpd13" name="Resources" width="160" order="8"/>', "")
    created.gan.write_text(text)
    record = json.loads(created.record.read_text())
    created.record.write_text(json.dumps({**record, "columns_added": []}))
    first = pull_stream("digital-signature", client=client, settings=settings, now=LATER)
    assert view_columns(first.gan.gan).count("tpd13") == 1
    assert first.summary.columns_added == ["Resources"]
    assert "Columns added to the task table" in first.gan.report.read_text()
    # hidden by hand in GanttProject: never added again
    text = first.gan.gan.read_text()
    first.gan.gan.write_text(text.replace('<field id="tpd13" name="Resources" width="160" order="8"/>', ""))
    second = pull_stream("digital-signature", client=client, settings=settings, now=LATER.replace(hour=11))
    assert "tpd13" not in view_columns(second.gan.gan) and second.summary.columns_added == []
    copy = rollback(store, "digital-signature", "v002", LATER.replace(hour=12)).version
    record = copy.read_record()
    assert record is not None and record.columns_added == ["tpd13"]


def test_the_test_columns_set_by_hand_survive_the_pull(
    store: StreamStore, stream_example: FakeJira, client: JiraClient, settings: Settings
) -> None:
    path = store.latest("digital-signature").gan
    tree = etree.parse(str(path), etree.XMLParser(strip_cdata=False))
    ids = {p.get("name"): p.get("id") for p in tree.iter("taskproperty")}
    [fd3] = tree.xpath("//task[customproperty[@taskproperty-id='tpc0' and @value='FD-3']]")
    etree.SubElement(fd3, "customproperty", {"taskproperty-id": ids["Test planned on"], "value": "2026-11-16"})
    etree.SubElement(fd3, "customproperty", {"taskproperty-id": ids["Test days"], "value": "3"})
    tree.write(str(path), xml_declaration=True, encoding="UTF-8")

    pull_stream("digital-signature", client=client, settings=settings, now=LATER)

    gan = read_gan(store.latest("digital-signature").gan)
    fd3_task = gan.by_key()["FD-3"]
    assert (gan.value(fd3_task, "Test planned on"), gan.value(fd3_task, "Test days")) == ("2026-11-16", "3")
