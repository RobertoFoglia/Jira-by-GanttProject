"""Building the first `.gan` version of a stream from the plan.

Element order and formats as GanttProject 3.4 writes them (see `ganttproject-3.4.xsd`):
- tasks nested by hierarchy; `duration` in working days; dependencies inside the predecessor task;
- `webLink` encoded like URLEncoder (spaces as "+", "/" and ":" encoded);
- holidays written in the calendar, so GanttProject counts the same working days;
- bar color from the issue status (`gan/colors.py`: Jira status plus red); risk reasons in the task note;
- a "Stream created" baseline with the starting dates, to compare later versions against.
"""

import uuid
from dataclasses import dataclass
from datetime import date
from urllib.parse import quote_plus

from lxml import etree

from jira_gantt.gan import columns
from jira_gantt.gan.colors import PALETTE, bar_status, risk_note, risk_reasons
from jira_gantt.models.jira import JiraIssue
from jira_gantt.models.stream import StreamDefinition
from jira_gantt.services.plan import Plan, PlanTask
from jira_gantt.workdays import WorkCalendar

GANTTPROJECT_VERSION = "3.4.3396"
FS_DEPENDENCY = "2"
DEFAULT_ROLE = "Default:1"
CREATION_BASELINE = "Stream created"
DURATION_COLUMN = "tpd6"  # TaskDefaultColumn.DURATION
NOTES_COLUMN = "tpd15"  # TaskDefaultColumn.NOTES

# Jira priority → GanttProject persistent value (3 lowest, 0 low, 1 normal, 2 high, 4 highest)
PRIORITIES = {
    "highest": "4", "massima": "4", "blocker": "4",  # Italian names too, for Jira instances in Italian
    "high": "2", "alta": "2", "critical": "2", "major": "2",
    "low": "0", "bassa": "0", "minor": "0",
    "lowest": "3", "minima": "3", "trivial": "3",
}  # fmt: skip

DEFAULT_TASK_PROPERTIES = (
    ("tpd0", "type", "icon"),
    ("tpd1", "priority", "icon"),
    ("tpd2", "info", "icon"),
    ("tpd3", "name", "text"),
    ("tpd4", "begindate", "date"),
    ("tpd5", "enddate", "date"),
    ("tpd6", "duration", "int"),
    ("tpd7", "completion", "int"),
    ("tpd8", "coordinator", "text"),
    ("tpd9", "predecessorsr", "text"),
)


@dataclass(frozen=True)
class GanDocument:
    tree: etree._ElementTree

    def to_bytes(self) -> bytes:
        return etree.tostring(self.tree, xml_declaration=True, encoding="UTF-8", pretty_print=True)


def build_gan(
    plan: Plan,
    *,
    stream: StreamDefinition,
    version: int,
    created: date,
    jira_url: str,
    calendar: WorkCalendar,
) -> GanDocument:
    builder = _Builder(plan, stream, jira_url, calendar)
    return GanDocument(builder.build(version, created))


class _Builder:
    def __init__(self, plan: Plan, stream: StreamDefinition, jira_url: str, calendar: WorkCalendar) -> None:
        self.plan = plan
        self.stream = stream
        self.jira_url = jira_url.rstrip("/")
        self.calendar = calendar
        self.columns = {name: f"tpc{i}" for i, (name, _) in enumerate(columns.JIRA_COLUMNS)}
        self.ids: dict[int, int] = {id(task): n for n, task in enumerate(plan.walk())}
        self.successors: dict[str, list[str]] = {}
        for link in plan.report.links:
            self.successors.setdefault(link.before, []).append(link.after)
        self.by_key = plan.by_key()
        self.issues = {t.issue.key: t.issue for t in plan.walk() if t.issue}
        self.created = date.min  # set by build(): it is the "today" of the colors
        assignees = sorted({t.issue.assignee for t in plan.walk() if t.issue and t.issue.assignee})
        self.resources = {name: n for n, name in enumerate(assignees)}

    def build(self, version: int, created: date) -> etree._ElementTree:
        self.created = created
        starts = [t.start for t in self.plan.walk() if t.start]
        first_day = min(starts, default=created)
        project = etree.Element(
            "project",
            attrib={
                "name": self.stream.name,
                "company": "",
                "webLink": "",
                "view-date": first_day.isoformat(),
                "view-index": "0",
                "version": GANTTPROJECT_VERSION,
                "locale": "en_US",
            },
        )
        description = etree.SubElement(project, "description")
        description.text = etree.CDATA(self._description(version, created))
        self._views(project)
        self._calendars(project, first_day)
        self._tasks(project)
        self._resources(project)
        self._allocations(project)
        etree.SubElement(project, "vacations")
        self._baseline(project, CREATION_BASELINE)
        etree.SubElement(project, "roles", attrib={"roleset-name": "Default"})
        return etree.ElementTree(project)

    # -- sections --------------------------------------------------------------------------------------

    def _description(self, version: int, created: date) -> str:
        lines = [
            f"Stream: {self.stream.name} ({self.stream.slug})",
            f"Version: v{version:03d} of {created.isoformat()}",
            f"Perimeter: {self.stream.perimeter.describe()}",
        ]
        if self.stream.description:
            lines.insert(1, self.stream.description)
        return "\n".join(lines)

    def _views(self, project: etree._Element) -> None:
        gantt = etree.SubElement(project, "view", id="gantt-chart")
        visible = [
            (self.columns[columns.KEY], columns.KEY, 100),
            ("tpd3", "Name", 320),
            (NOTES_COLUMN, "Notes", 200),  # default columns need no taskproperty: GanttProject knows them (tpd0..tpd18)
            (DURATION_COLUMN, "Duration", 70),
            ("tpd4", "Begin date", 100),
            ("tpd5", "End date", 100),
            (self.columns[columns.STATUS], columns.STATUS, 110),
            (self.columns[columns.ASSIGNEE], columns.ASSIGNEE, 140),
        ]
        for order, (field_id, name, width) in enumerate(visible):
            etree.SubElement(gantt, "field", id=field_id, name=name, width=str(width), order=str(order))
        resources = etree.SubElement(project, "view", id="resource-table")
        etree.SubElement(resources, "field", id="0", name="Name", width="200", order="0")
        etree.SubElement(resources, "field", id="1", name="Default role", width="150", order="1")

    def _calendars(self, project: etree._Element, first_day: date) -> None:
        calendars = etree.SubElement(project, "calendars")
        day_types = etree.SubElement(calendars, "day-types")
        etree.SubElement(day_types, "day-type", id="0")
        etree.SubElement(day_types, "day-type", id="1")
        week = {"sun": "1", "mon": "0", "tue": "0", "wed": "0", "thu": "0", "fri": "0", "sat": "1"}
        etree.SubElement(day_types, "default-week", attrib={"id": "1", "name": "default", **week})
        etree.SubElement(day_types, "only-show-weekends", value="false")
        etree.SubElement(day_types, "overriden-day-types")
        etree.SubElement(day_types, "days")
        last_day = max((self.calendar.add(t.start, t.duration) for t in self.plan.walk() if t.start), default=first_day)
        span = (date(first_day.year, 1, 1), date(last_day.year + 1, 12, 31))
        for day, name in self.calendar.holidays_between(*span):
            event = etree.SubElement(
                calendars, "date", year=str(day.year), month=str(day.month), date=str(day.day), type="HOLIDAY"
            )
            event.text = etree.CDATA(name)

    def _baseline(self, project: etree._Element, name: str) -> None:
        """Baseline with the current state of every task, as GanttProject saves it (HistorySaver)."""
        previous = etree.SubElement(project, "previous")
        baseline = etree.SubElement(previous, "previous-tasks", attrib={"name": name})
        for task in self.plan.walk():
            if task.start is None:
                raise ValueError(f"task without a start date: {task.name}")
            etree.SubElement(
                baseline,
                "previous-task",
                attrib={
                    "id": str(self.ids[id(task)]),
                    "start": task.start.isoformat(),
                    "duration": str(task.duration),
                    "meeting": "false",
                    "super": "true" if task.is_summary else "false",
                },
            )

    def _tasks(self, project: etree._Element) -> None:
        tasks = etree.SubElement(project, "tasks", attrib={"empty-milestones": "true"})
        properties = etree.SubElement(tasks, "taskproperties")
        for prop_id, name, value_type in DEFAULT_TASK_PROPERTIES:
            etree.SubElement(properties, "taskproperty", id=prop_id, name=name, type="default", valuetype=value_type)
        for name, value_type in columns.JIRA_COLUMNS:
            etree.SubElement(
                properties,
                "taskproperty",
                id=self.columns[name],
                name=name,
                type="custom",
                valuetype=value_type,
            )
        for root in self.plan.roots:
            self._task(tasks, root)

    def _task(self, parent: etree._Element, task: PlanTask) -> None:
        if task.start is None:
            raise ValueError(f"task without a start date: {task.name}")
        issue = task.issue
        attrs = {
            "id": str(self.ids[id(task)]),
            "uid": self._uid(task),
            "name": task.name,
            "color": PALETTE[bar_status(task, self.issues, self.created, self.calendar)],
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
        if reasons := risk_reasons(task, self.created, self.calendar):
            notes = etree.SubElement(element, "notes")  # first child of the task, as in TaskSaver
            notes.text = etree.CDATA(risk_note(reasons, self.created))
        if issue:
            for successor in self.successors.get(issue.key, []):
                etree.SubElement(
                    element,
                    "depend",
                    id=str(self.ids[id(self.by_key[successor])]),
                    type=FS_DEPENDENCY,
                    difference="0",
                    hardness="Strong",
                )
            for name, value in self._custom_values(task, issue):
                etree.SubElement(
                    element, "customproperty", attrib={"taskproperty-id": self.columns[name], "value": value}
                )
        for child in task.children:
            self._task(element, child)

    def _custom_values(self, task: PlanTask, issue: JiraIssue) -> list[tuple[str, str]]:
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

    def _resources(self, project: etree._Element) -> None:
        resources = etree.SubElement(project, "resources")
        for name, resource_id in self.resources.items():
            etree.SubElement(
                resources,
                "resource",
                id=str(resource_id),
                name=name,
                function=DEFAULT_ROLE,
                contacts="",
                phone="",
            )

    def _allocations(self, project: etree._Element) -> None:
        allocations = etree.SubElement(project, "allocations")
        for task in self.plan.walk():
            if task.is_summary or not (task.issue and task.issue.assignee):
                continue
            etree.SubElement(
                allocations,
                "allocation",
                attrib={
                    "task-id": str(self.ids[id(task)]),
                    "resource-id": str(self.resources[task.issue.assignee]),
                    "function": DEFAULT_ROLE,
                    "responsible": "true",
                    "load": "100.0",
                },
            )

    def _uid(self, task: PlanTask) -> str:
        """Stable uid: from the issue URL, or from the stream and the name for groups."""
        seed = f"{self.jira_url}/browse/{task.key}" if task.key else f"stream:{self.stream.slug}/{task.name}"
        return uuid.uuid5(uuid.NAMESPACE_URL, seed).hex
