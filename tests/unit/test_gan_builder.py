from datetime import date

import pytest
from lxml import etree

from jira_gantt.gan import build_gan, validate
from jira_gantt.models.stream import Perimeter, StreamDefinition
from jira_gantt.services.plan import build_plan
from jira_gantt.workdays import WorkCalendar
from tests.conftest import JIRA_URL, NOW, FakeJira, mapped_issues


@pytest.fixture
def document(stream_example: FakeJira) -> etree._ElementTree:
    cal = WorkCalendar()
    issues = mapped_issues(stream_example)
    plan = build_plan(issues, date(2026, 10, 22), cal, hours_per_day=8)
    stream = StreamDefinition(
        slug="firma-digitale", nome="Firma digitale", perimetro=Perimeter(ticket=["FD-1"]), creato_il=NOW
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
    assert root.get("name") == "Firma digitale"
    assert root.get("version") == "3.4.3396"
    description = root.findtext("description") or ""
    assert "Versione: v001 del 2026-10-22" in description
    assert "Ticket: FD-1" in description


def test_hierarchy_dates_and_dependency_in_predecessor(document: etree._ElementTree) -> None:
    epic = task(document, "FD-1")
    assert [c.get("name") for c in epic.findall("task")] == [
        "Firma del contratto",
        "Archivio dei contratti firmati",
        "Notifiche & avvisi <email>",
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


def test_jira_id_is_the_first_visible_column(document: etree._ElementTree) -> None:
    gantt = document.find("view[@id='gantt-chart']")
    assert gantt is not None
    assert [f.get("name") for f in gantt.findall("field")][:2] == ["ID Jira", "Nome"]


def test_custom_columns_and_estimate_source(document: etree._ElementTree) -> None:
    names = {p.get("id"): p.get("name") for p in document.iter("taskproperty") if p.get("type") == "custom"}
    assert names["tpc0"] == "ID Jira"
    values = {c.get("taskproperty-id"): c.get("value") for c in task(document, "FD-4").findall("customproperty")}
    assert values["tpc6"] == "da stimare"
    assert values["tpc2"] == "Da fare"


def test_resources_allocated_only_to_leaves(document: etree._ElementTree) -> None:
    assert [r.get("name") for r in document.iter("resource")] == ["Laura Bianchi"]
    allocated = {a.get("task-id") for a in document.iter("allocation")}
    assert allocated == {task(document, "FD-21").get("id")}  # FD-2 è riassuntivo: niente allocazione


def test_holidays_are_written_in_calendar(document: etree._ElementTree) -> None:
    christmas = document.xpath("//calendars/date[@year='2026' and @month='12' and @date='25']")
    assert isinstance(christmas, list) and len(christmas) == 1


def test_creation_baseline_matches_tasks(document: etree._ElementTree) -> None:
    baselines = document.findall("previous/previous-tasks")
    assert [b.get("name") for b in baselines] == ["Creazione stream"]
    saved = {p.get("id"): p for p in baselines[0]}
    tasks = list(document.iter("task"))
    assert set(saved) == {t.get("id") for t in tasks}  # tutti i task, riassuntivi compresi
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
    column = names["In corso dal"]
    assert column == "tpc8"  # in fondo: gli id delle colonne precedenti non cambiano
    values = {c.get("taskproperty-id"): c.get("value") for c in task(document, "FD-21").findall("customproperty")}
    assert values[column] == "2026-10-15"


@pytest.mark.parametrize(
    ("key", "color"),
    [("FD-22", "#43A047"), ("FD-4", "#9E9E9E"), ("FD-3", "#9E9E9E"), ("FD-21", "#1E88E5")],
)
def test_bar_color_follows_issue_status(document: etree._ElementTree, key: str, color: str) -> None:
    assert task(document, key).get("color") == color


def test_at_risk_task_has_a_note_with_the_reason(document: etree._ElementTree) -> None:
    at_risk = task(document, "FD-4")
    assert at_risk[0].tag == "notes"  # primo figlio, come lo scrive GanttProject
    assert (at_risk.findtext("notes") or "").startswith("A rischio (calcolato il 2026-10-22):\n- da stimare")
    assert task(document, "FD-3").find("notes") is None
