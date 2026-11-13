from datetime import date

import pytest
from lxml import etree

from jira_gantt.gan import build_gan, validate
from jira_gantt.gan.builder import add_view_column, set_view_columns
from jira_gantt.models.stream import Perimeter, StreamDefinition
from jira_gantt.services.plan import build_plan
from jira_gantt.workdays import WorkCalendar
from tests.conftest import JIRA_URL, NOW, FakeJira, mapped_issues, raw_issue


@pytest.fixture
def document(stream_example: FakeJira) -> etree._ElementTree:
    cal = WorkCalendar()
    issues = mapped_issues(stream_example)
    plan = build_plan(issues, date(2026, 10, 22), cal, hours_per_day=8)
    stream = StreamDefinition(
        slug="digital-signature", name="Digital signature", perimeter=Perimeter(tickets=["FD-1"]), created_at=NOW
    )
    return build_gan(plan, stream=stream, version=1, created=NOW.date(), jira_url=JIRA_URL, calendar=cal).tree


def task(document: etree._ElementTree, key: str) -> etree._Element:
    found = document.xpath(f"//task[customproperty[@taskproperty-id='tpc0' and @value='{key}']]")
    assert isinstance(found, list) and len(found) == 1
    element = found[0]
    assert isinstance(element, etree._Element)
    return element


def test_document_is_valid_against_xsd(document: etree._ElementTree) -> None:
    assert validate(document) == []


def test_project_is_named_after_stream(document: etree._ElementTree) -> None:
    root = document.getroot()
    assert root.get("name") == "Digital signature"
    assert root.get("version") == "3.4.3396"
    description = root.findtext("description") or ""
    assert "Version: v001 of 2026-10-22" in description
    assert "Tickets: FD-1" in description


def test_hierarchy_dates_and_dependency_in_predecessor(document: etree._ElementTree) -> None:
    epic = task(document, "FD-1")
    assert [c.get("name") for c in epic.findall("task")] == [
        "Contract signing",
        "Signed contracts archive",
        "Notifications & alerts <email>",
    ]
    story = task(document, "FD-2")
    successor = task(document, "FD-3")
    depend = story.find("depend")
    assert depend is not None
    assert (depend.get("id"), depend.get("type"), depend.get("hardness")) == (successor.get("id"), "2", "Strong")
    assert (successor.get("start"), successor.get("duration")) == ("2026-10-26", "3")
    assert successor.get("priority") == "2"  # High


def test_done_issue_is_complete_and_weblink_encoded(document: etree._ElementTree) -> None:
    done = task(document, "FD-22")
    assert done.get("complete") == "100"
    assert done.get("webLink") == "http%3A%2F%2Fjira.test%3A8080%2Fbrowse%2FFD-22"


def test_visible_columns_order(document: etree._ElementTree) -> None:
    gantt = document.find("view[@id='gantt-chart']")
    assert gantt is not None
    assert [(f.get("id"), f.get("name")) for f in gantt.findall("field")] == [
        ("tpc0", "Jira ID"),
        ("tpd3", "Name"),
        ("tpc3", "Assignee"),
        ("tpd6", "Duration"),
        ("tpd5", "End date"),
        ("tpd4", "Begin date"),
        ("tpc2", "Status"),
        ("tpd15", "Notes"),
        ("tpd13", "Resources"),
    ]


def test_custom_columns_and_estimate_source(document: etree._ElementTree) -> None:
    names = {p.get("id"): p.get("name") for p in document.iter("taskproperty") if p.get("type") == "custom"}
    assert names["tpc0"] == "Jira ID"
    values = {c.get("taskproperty-id"): c.get("value") for c in task(document, "FD-4").findall("customproperty")}
    assert values["tpc6"] == "to estimate"
    assert values["tpc2"] == "To Do"


def test_resources_allocated_only_to_leaves(document: etree._ElementTree) -> None:
    assert [r.get("name") for r in document.iter("resource")] == ["Laura Bianchi"]
    allocated = {a.get("task-id") for a in document.iter("allocation")}
    assert allocated == {task(document, "FD-21").get("id")}  # FD-2 is a summary: no allocation


def test_holidays_are_written_in_calendar(document: etree._ElementTree) -> None:
    christmas = document.xpath("//calendars/date[@year='2026' and @month='12' and @date='25']")
    assert isinstance(christmas, list) and len(christmas) == 1


def test_creation_baseline_matches_tasks(document: etree._ElementTree) -> None:
    baselines = document.findall("previous/previous-tasks")
    assert [b.get("name") for b in baselines] == ["Stream created", "Week 2026-W43"]
    saved = {p.get("id"): p for p in baselines[0]}
    tasks = list(document.iter("task"))
    assert set(saved) == {t.get("id") for t in tasks}  # every task, summaries included
    for t in tasks:
        snapshot = saved[t.get("id")]
        assert (snapshot.get("start"), snapshot.get("duration")) == (t.get("start"), t.get("duration"))
        assert snapshot.get("super") == ("true" if t.find("task") is not None else "false")


def test_uids_are_stable(stream_example: FakeJira, document: etree._ElementTree) -> None:
    import uuid

    expected = uuid.uuid5(uuid.NAMESPACE_URL, f"{JIRA_URL}/browse/FD-1").hex
    assert task(document, "FD-1").get("uid") == expected


def test_started_at_column(document: etree._ElementTree) -> None:
    names = {p.get("name"): p.get("id") for p in document.iter("taskproperty") if p.get("type") == "custom"}
    column = names["In progress since"]
    assert column == "tpc8"  # appended at the end: earlier column ids do not change
    values = {c.get("taskproperty-id"): c.get("value") for c in task(document, "FD-21").findall("customproperty")}
    assert values[column] == "2026-10-15"


@pytest.mark.parametrize(
    ("key", "color"),
    [("FD-22", "#43A047"), ("FD-4", "#9E9E9E"), ("FD-3", "#9E9E9E"), ("FD-21", "#FB8C00")],  # FD-21: behind
)
def test_bar_color_follows_issue_status(document: etree._ElementTree, key: str, color: str) -> None:
    assert task(document, key).get("color") == color


def test_at_risk_task_has_a_note_with_the_reason(document: etree._ElementTree) -> None:
    at_risk = task(document, "FD-4")
    assert at_risk[0].tag == "notes"  # first child, as GanttProject writes it
    assert (at_risk.findtext("notes") or "").startswith(
        "[jira-gantt]\nAt risk (computed on 2026-10-22):\n- to estimate"
    )
    assert task(document, "FD-3").find("notes") is None


def test_suspended_issue_is_written_as_linked_segments(fake_jira: FakeJira) -> None:
    from jira_gantt.gan.reader import parse_tree

    fake_jira.add(
        raw_issue(
            "T-1",
            "Task",
            "Suspended work",
            status="In Progress",
            remaining_h=16,
            assignee="Laura Bianchi",
            history=[("2026-10-05", "In Progress"), ("2026-10-08", "Suspended"), ("2026-10-15", "In Progress")],
        )
    )
    cal = WorkCalendar()
    plan = build_plan(mapped_issues(fake_jira), date(2026, 10, 22), cal, hours_per_day=8)
    stream = StreamDefinition(slug="s", name="S", perimeter=Perimeter(tickets=["FD-1"]), created_at=NOW)
    tree = build_gan(plan, stream=stream, version=1, created=NOW.date(), jira_url=JIRA_URL, calendar=cal).tree
    assert validate(tree) == []
    gan = parse_tree(tree)
    issue_task = gan.by_key()["T-1"]
    first, second = issue_task.children
    assert (first.name, second.name) == ("T-1 part 1", "T-1 part 2")
    assert gan.value(first, "Segment of") == "T-1"
    depend = first.element.find("depend")
    assert depend is not None
    assert (depend.get("id"), depend.get("difference")) == (str(second.id), "5")
    assert first.color == second.color == "#1E88E5"  # the color of the issue: in progress
    assert "Suspended 2026-10-08 → 2026-10-15" in (issue_task.element.findtext("notes") or "")
    allocated = {a.get("task-id") for a in tree.iter("allocation")}
    assert allocated == {str(first.id), str(second.id)}


def fields(document: etree._ElementTree) -> list[tuple[str, str, str, str]]:
    view = document.getroot().find("view[@id='gantt-chart']")
    assert view is not None
    return [(f.get("id", ""), f.get("name", ""), f.get("width", ""), f.get("order", "")) for f in view.findall("field")]


def as_ganttproject_saves_it(document: etree._ElementTree) -> None:
    """A view as GanttProject 3.3 writes it: localized names, a repeated order, the filter options after the fields."""
    view = document.getroot().find("view[@id='gantt-chart']")
    assert view is not None
    view.set("zooming-state", "default:2")
    for field in view.findall("field"):
        field.set("name", {"tpd3": "Nome", "tpd6": "Durata"}.get(field.get("id", ""), field.get("name", "")))
    view.find("field[@id='tpd6']").set("order", "2")  # type: ignore[union-attr]
    for option in ("filter.completedTasks", "filter.overdueTasks"):
        etree.SubElement(view, "option", id=option, value="false")


def test_set_view_columns_rewrites_only_the_fields(document: etree._ElementTree) -> None:
    as_ganttproject_saves_it(document)
    set_view_columns(document.getroot(), [("tpc2", 120), ("tpd3", 300), ("tpd6", 60), ("tpc4", 90)])
    assert fields(document) == [
        ("tpc2", "Status", "120", "0"),
        ("tpd3", "Nome", "300", "1"),  # the name GanttProject gave it stays
        ("tpd6", "Durata", "60", "2"),
        ("tpc4", "Story points", "90", "3"),  # shown for the first time: named after its custom column
    ]
    view = document.getroot().find("view[@id='gantt-chart']")
    assert view is not None and view.get("zooming-state") == "default:2"
    assert [child.tag for child in view] == ["field"] * 4 + ["option"] * 2  # fields first, as GanttProject writes
    assert validate(document) == []


@pytest.mark.parametrize(
    ("layout", "message"),
    [
        ([("tpd3", 100), ("tpc99", 50)], "unknown columns: tpc99"),
        ([("tpc0", 100)], "Name column cannot be hidden"),
        ([("tpd3", 100), ("tpd3", 50)], "listed twice"),
    ],
)
def test_set_view_columns_rejects(document: etree._ElementTree, layout: list[tuple[str, int]], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        set_view_columns(document.getroot(), layout)


def test_add_view_column_goes_before_the_options(document: etree._ElementTree) -> None:
    as_ganttproject_saves_it(document)
    view = document.getroot().find("view[@id='gantt-chart']")
    assert view is not None
    view.remove(view.find("field[@id='tpd13']"))  # type: ignore[arg-type]
    assert add_view_column(document.getroot(), "tpd13", "Resources", 160)
    assert [child.tag for child in view][-3:] == ["field", "option", "option"]
    assert fields(document)[-1][0] == "tpd13"
