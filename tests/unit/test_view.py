import shutil
from datetime import date, timedelta
from pathlib import Path

from lxml import etree

from jira_gantt.gan.assignment import set_assignee
from jira_gantt.gan.colors import PALETTE, BarStatus
from jira_gantt.gan.reader import read_gan
from jira_gantt.services.streams import StreamStore
from jira_gantt.services.targets import resolve_folder, resolve_targets
from jira_gantt.services.view import GanttView, gantt_view, revision
from jira_gantt.workdays import WorkCalendar
from tests.unit.test_pull import edit_by_hand

TODAY = date(2026, 10, 22)


def test_view_of_the_latest_version(store: StreamStore) -> None:
    [target] = resolve_targets(store, ["digital-signature"])
    view = gantt_view(target, TODAY)
    assert (view.title, view.slug, view.version) == ("Digital signature", "digital-signature", "v001")
    assert view.read_at == "2026-10-22 10:30"
    by_key = {task.key: task for task in view.tasks}
    epic, story = by_key["FD-1"], by_key["FD-3"]
    assert epic.summary and epic.level == 0 and story.parent is not None
    assert story.end > story.start and story.last < story.end
    assert story.last.weekday() < 5  # the last working day, never a weekend
    assert view.start < min(task.start for task in view.tasks) and view.end > max(task.end for task in view.tasks)
    assert any(dep.type == 2 for dep in view.dependencies)  # FD-2 blocks FD-3: finish-to-start
    assert [b.name for b in view.baselines] == ["Stream created", "Week 2026-W43"]
    assert set(view.baselines[0].tasks) == {task.id for task in view.tasks}


def test_revision_changes_when_the_file_is_saved(store: StreamStore) -> None:
    [target] = resolve_targets(store, ["digital-signature"])
    before = revision(target)
    edit_by_hand(store.latest("digital-signature").gan, "FD-3", color="#123456")
    assert revision(target) != before
    assert next(t for t in gantt_view(target, TODAY).tasks if t.key == "FD-3").color == "#123456"


def test_columns_are_those_of_the_ganttproject_table(store: StreamStore) -> None:
    [target] = resolve_targets(store, ["digital-signature"])
    view = gantt_view(target, TODAY)
    shown = [column.name for column in view.columns if column.visible]
    assert shown == [
        "Jira ID",
        "Name",
        "Assignee",
        "Duration",
        "End date",
        "Begin date",
        "Status",
        "Notes",
        "Resources",
    ]
    hidden = {column.name for column in view.columns if not column.visible}
    assert {"Type", "Story points", "Estimate source", "Priority", "Outline number"} <= hidden
    assert "Resources" not in hidden  # chosen in the page
    story = next(task for task in view.tasks if task.key == "FD-3")
    ids = {column.name: column.id for column in view.columns}
    assert story.values[ids["Jira ID"]] == "FD-3"
    assert story.values[ids["Name"]] == story.name
    assert story.values[ids["End date"]] == story.last.isoformat()  # GanttProject shows the last day
    assert story.values[ids["Duration"]] == str(story.duration)
    assert story.values[ids["Priority"]] == "High"
    assert story.values[ids["Outline number"]].count(".") == story.level


def overload(store: StreamStore, name: str = "Anna Verdi") -> None:
    """FD-3 (3 days) and FD-4 (1 day) on the same person, both from Monday 2026-10-26; the epic allocated too."""
    path = store.latest("digital-signature").gan
    gan = read_gan(path)
    by_key = gan.by_key()
    for key in ("FD-3", "FD-4"):
        by_key[key].element.set("start", "2026-10-26")
        set_assignee(gan, by_key[key], name)
    allocations = gan.project.find("allocations")
    assert allocations is not None
    resource_id = next(r.get("id") for r in gan.project.iter("resource") if r.get("name") == name)
    etree.SubElement(
        allocations,
        "allocation",
        {
            "task-id": str(by_key["FD-1"].id),
            "resource-id": str(resource_id),
            "function": "Default:1",
            "responsible": "false",
            "load": "100.0",
        },
    )
    path.write_bytes(etree.tostring(gan.tree, xml_declaration=True, encoding="UTF-8"))


def test_column_kinds(store: StreamStore) -> None:
    [target] = resolve_targets(store, ["digital-signature"])
    kinds = {column.name: column.kind for column in gan_view_of(store).columns}
    assert kinds["Begin date"] == kinds["Jira due date"] == "date"
    assert kinds["Duration"] == "int" and kinds["Completion"] == "percent" and kinds["Story points"] == "double"
    assert kinds["Name"] == kinds["Jira ID"] == "text"
    assert target.slug == "digital-signature"


def gan_view_of(store: StreamStore) -> GanttView:
    [target] = resolve_targets(store, ["digital-signature"])
    return gantt_view(target, TODAY)


def test_resource_load_like_ganttproject(store: StreamStore) -> None:
    overload(store)
    anna = next(r for r in gan_view_of(store).resources if r.name == "Anna Verdi")
    assert len(anna.assignments) == 3  # FD-3, FD-4 and the epic
    loads = [(s.start.isoformat(), s.end.isoformat(), s.percent) for s in anna.load]
    # Monday both (200%), then FD-3 alone; the epic (a summary) is not counted twice
    assert loads == [("2026-10-26", "2026-10-27", 200.0), ("2026-10-27", "2026-10-29", 100.0)]
    assert anna.peak == 200.0
    nobody = [r for r in gan_view_of(store).resources if not r.assignments]
    assert nobody and all(r.load == [] and r.peak == 0 for r in nobody)


def test_no_load_on_weekends(store: StreamStore) -> None:
    path = store.latest("digital-signature").gan
    gan = read_gan(path)
    story = gan.by_key()["FD-3"]
    story.element.set("start", "2026-10-29")  # Thursday, 3 working days: Thu, Fri, Mon
    set_assignee(gan, story, "Anna Verdi")
    path.write_bytes(etree.tostring(gan.tree, xml_declaration=True, encoding="UTF-8"))
    anna = next(r for r in gan_view_of(store).resources if r.name == "Anna Verdi")
    assert [(s.start.isoformat(), s.end.isoformat()) for s in anna.load] == [
        ("2026-10-29", "2026-10-31"),
        ("2026-11-02", "2026-11-03"),
    ]


def test_bars_end_on_their_last_working_day(store: StreamStore) -> None:
    """A task ending on a Friday stops on Friday: its bar never covers the weekend (nor a holiday after it)."""
    path = store.latest("digital-signature").gan
    gan = read_gan(path)
    friday = gan.by_key()["FD-4"]
    friday.element.set("start", "2026-10-30")  # Friday, 1 day; Saturday 31, Sunday 1 November (also a holiday)
    friday.element.set("duration", "1")
    path.write_bytes(etree.tostring(gan.tree, xml_declaration=True, encoding="UTF-8"))
    view = gan_view_of(store)
    task = next(t for t in view.tasks if t.key == "FD-4")
    assert (task.start.isoformat(), task.last.isoformat(), task.end.isoformat()) == (
        "2026-10-30",
        "2026-10-30",
        "2026-10-31",
    )
    calendar = WorkCalendar()
    for t in view.tasks:  # every bar, not only this one
        if t.milestone or t.duration == 0:
            assert t.end == t.start
            continue
        assert t.end == t.last + timedelta(days=1) and calendar.is_workday(t.last), t.name
        assert calendar.count(t.start, t.end) == t.duration, t.name
    for baseline in view.baselines:
        for start, end in baseline.tasks.values():
            assert end == start or calendar.is_workday(end - timedelta(days=1)), baseline.name


def test_a_file_outside_the_streams_is_colored_by_progress(store: StreamStore, tmp_path: Path) -> None:
    """Colors chosen for another meaning (here every bar red, as a level of the tree) give way to dates and %."""
    tree = etree.parse(str(store.latest("digital-signature").gan))
    status = next(p.get("id") for p in tree.iter("taskproperty") if p.get("name") == "Status")
    for prop in tree.xpath(f"//customproperty[@taskproperty-id='{status}']"):
        prop.getparent().remove(prop)  # no Status: dates and % complete alone
    for task in tree.iter("task"):
        task.set("color", "#E53935")
    (tmp_path / "plan.gan").write_bytes(etree.tostring(tree))
    [target] = resolve_folder(store, tmp_path)
    view = gantt_view(target, TODAY)
    for task in view.tasks:
        if task.complete >= 100:
            assert (task.color, task.phase) == (PALETTE[BarStatus.DONE], "ready")
        elif task.last < TODAY:
            assert task.color == PALETTE[BarStatus.LATE] and task.status_color == PALETTE[BarStatus.IN_PROGRESS]
        elif task.start > TODAY:
            assert (task.color, task.status_color, task.phase) == (PALETTE[BarStatus.TO_DO],) * 2 + ("to do",)
        else:
            assert task.status_color == PALETTE[BarStatus.IN_PROGRESS]
    assert any(task.color != PALETTE[BarStatus.LATE] for task in view.tasks)


def test_a_version_of_a_stream_keeps_its_colors(store: StreamStore) -> None:
    version = store.latest("digital-signature").gan
    edit_by_hand(version, "FD-3", color="#E53935")
    [target] = resolve_folder(store, version.parent)  # history/: a version given through its folder
    assert target.in_stream
    assert next(t for t in gantt_view(target, TODAY).tasks if t.key == "FD-3").color == "#E53935"


def test_a_file_outside_the_streams_follows_its_status(store: StreamStore, tmp_path: Path) -> None:
    gan = store.latest("digital-signature").gan
    edit_by_hand(gan, "FD-3", color="#E53935")
    shutil.copyfile(gan, tmp_path / "plan.gan")
    [target] = resolve_folder(store, tmp_path)
    by_key = {task.key: task for task in gantt_view(target, TODAY).tasks}
    task = by_key["FD-3"]
    assert task.status == "To Do" and task.phase == "to do"
    assert task.status_color == PALETTE[BarStatus.TO_DO]  # the Status, not the red of the file
    assert task.color == PALETTE[BarStatus.LATE if task.last < TODAY else BarStatus.TO_DO]  # red only if past
