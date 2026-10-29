from datetime import date

from jira_gantt.services.streams import StreamStore
from jira_gantt.services.targets import resolve_targets
from jira_gantt.services.view import gantt_view, revision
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
    assert shown == ["Jira ID", "Name", "Notes", "Duration", "Begin date", "End date", "Status", "Assignee"]
    hidden = {column.name for column in view.columns if not column.visible}
    assert {"Type", "Story points", "Estimate source", "Priority", "Outline number"} <= hidden  # chosen in the page
    story = next(task for task in view.tasks if task.key == "FD-3")
    ids = {column.name: column.id for column in view.columns}
    assert story.values[ids["Jira ID"]] == "FD-3"
    assert story.values[ids["Name"]] == story.name
    assert story.values[ids["End date"]] == story.last.isoformat()  # GanttProject shows the last day
    assert story.values[ids["Duration"]] == str(story.duration)
    assert story.values[ids["Priority"]] == "High"
    assert story.values[ids["Outline number"]].count(".") == story.level
