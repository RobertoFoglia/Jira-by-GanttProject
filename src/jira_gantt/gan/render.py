"""Writing one task of the plan as a `.gan` element: shared by the first version (`builder`) and by `pull`.

Children order inside a task, as GanttProject writes it (TaskSaver): notes, depend*, customproperty*, task*.
"""

import uuid
from datetime import date
from urllib.parse import quote_plus

from lxml import etree

from jira_gantt.gan import columns, notes
from jira_gantt.gan.colors import PALETTE, bar_status, flag_note, risk_note, risk_reasons, suspension_notes
from jira_gantt.models.jira import JiraIssue
from jira_gantt.services.plan import PlanTask
from jira_gantt.workdays import WorkCalendar

FS_DEPENDENCY = "2"

# Jira priority → GanttProject persistent value (3 lowest, 0 low, 1 normal, 2 high, 4 highest)
PRIORITIES = {
    "highest": "4", "massima": "4", "blocker": "4",  # Italian names too, for Jira instances in Italian
    "high": "2", "alta": "2", "critical": "2", "major": "2",
    "low": "0", "bassa": "0", "minor": "0",
    "lowest": "3", "minima": "3", "trivial": "3",
}  # fmt: skip


class TaskRenderer:
    def __init__(
        self,
        *,
        column_ids: dict[str, str],
        issues: dict[str, JiraIssue],
        today: date,
        calendar: WorkCalendar,
        jira_url: str,
        slug: str,
    ) -> None:
        self.column_ids = column_ids
        self.issues = issues
        self.today = today
        self.calendar = calendar
        self.jira_url = jira_url.rstrip("/")
        self.slug = slug

    def color(self, task: PlanTask) -> str:
        if task.owner is not None:
            # a segment shows the status of its issue; lateness is the issue's, not of a part already worked
            task = PlanTask(name=task.name, issue=task.owner)
        return PALETTE[bar_status(task, self.issues, self.today, self.calendar)]

    def app_notes(self, task: PlanTask) -> list[str]:
        """Lines of the application section of the note: flag first, then the risks."""
        lines = []
        if task.issue is not None and (flag := flag_note(task.issue)):
            lines.append(flag)
        if task.issue is not None:
            lines.extend(suspension_notes(task.issue))
        if reasons := risk_reasons(task, self.today, self.calendar):
            lines.extend(risk_note(reasons, self.today).split("\n"))
        return lines

    def custom_values(self, task: PlanTask) -> list[tuple[str, str]]:
        issue = task.issue
        if task.owner is not None:
            return [(columns.SEGMENT_OF, task.owner.key)]
        if issue is None:
            return []
        values = [
            (columns.KEY, issue.key),
            (columns.TYPE, issue.type_name),
            (columns.STATUS, issue.status),
            (columns.ASSIGNEE, issue.assignee or ""),
            (columns.STORY_POINTS, f"{issue.story_points}" if issue.story_points is not None else ""),
            (columns.JIRA_DUE_DATE, issue.due_date.isoformat() if issue.due_date else ""),
            (columns.ESTIMATE_SOURCE, task.estimate_source),
            (columns.JIRA_ESTIMATE_DAYS, str(task.jira_estimate_days) if task.jira_estimate_days else ""),
            (columns.STARTED_AT, issue.started_at.isoformat() if issue.started_at else ""),
            (columns.UNDER_REVIEW_SINCE, issue.review_since.isoformat() if issue.review_since else ""),
            (columns.RELEASED_ON, issue.released_at.isoformat() if issue.released_at else ""),
        ]
        return [(name, value) for name, value in values if value]

    def uid(self, task: PlanTask) -> str:
        """Stable uid: from the issue URL, or from the stream and the name for groups."""
        seed = f"{self.jira_url}/browse/{task.key}" if task.key else f"stream:{self.slug}/{task.name}"
        return uuid.uuid5(uuid.NAMESPACE_URL, seed).hex

    def write(
        self, parent: etree._Element, task: PlanTask, task_id: int, successors: list[tuple[int, int]]
    ) -> etree._Element:
        """The task element without its children tasks, which the caller appends; successors are (id, lag)."""
        if task.start is None:
            raise ValueError(f"task without a start date: {task.name}")
        issue = task.issue
        attrs = {
            "id": str(task_id),
            "uid": self.uid(task),
            "name": task.name,
            "color": self.color(task),
            "meeting": "false",
            "start": task.start.isoformat(),
            "duration": str(task.duration),
            "complete": str(task.complete),
        }
        if issue and (priority := PRIORITIES.get((issue.priority or "").lower())):
            attrs["priority"] = priority
        if issue:
            attrs["webLink"] = quote_plus(f"{self.jira_url}/browse/{issue.key}")
        attrs["expand"] = "true"
        element = etree.SubElement(parent, "task", attrib=attrs)
        if app_lines := self.app_notes(task):
            set_notes(element, notes.compose("", app_lines))
        for successor_id, lag in successors:
            add_dependency(element, successor_id, lag)
        for name, value in self.custom_values(task):
            set_custom(element, self.column_ids[name], value)
        return element


def set_notes(element: etree._Element, text: str) -> None:
    """Sets (or removes, with an empty text) the notes of a task; notes are always its first child."""
    existing = element.find("notes")
    if not text:
        if existing is not None:
            element.remove(existing)
        return
    if existing is None:
        existing = etree.Element("notes")
        element.insert(0, existing)
    existing.text = etree.CDATA(text)


def add_dependency(element: etree._Element, successor_id: int, lag: int = 0) -> None:
    """A finish-to-start dependency, inside the predecessor, after the notes and before custom values and tasks."""
    if any(d.get("id") == str(successor_id) for d in element.findall("depend")):
        return
    depend = etree.Element("depend", id=str(successor_id), type=FS_DEPENDENCY, difference=str(lag), hardness="Strong")
    position = next((i for i, child in enumerate(element) if child.tag in ("customproperty", "task")), len(element))
    element.insert(position, depend)


def set_custom(element: etree._Element, column_id: str, value: str) -> None:
    """Sets (or removes, with an empty value) a custom column value, before the children tasks."""
    existing = next((c for c in element.findall("customproperty") if c.get("taskproperty-id") == column_id), None)
    if not value:
        if existing is not None:
            element.remove(existing)
        return
    if existing is None:
        existing = etree.Element("customproperty", attrib={"taskproperty-id": column_id, "value": value})
        position = next((i for i, child in enumerate(element) if child.tag == "task"), len(element))
        element.insert(position, existing)
    existing.set("value", value)
