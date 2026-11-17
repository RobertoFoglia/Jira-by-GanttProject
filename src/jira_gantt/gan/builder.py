"""Building the first `.gan` version of a stream from the plan.

Element order and formats as GanttProject 3.4 writes them (see `ganttproject-3.4.xsd`):
- tasks nested by hierarchy; `duration` in working days; dependencies inside the predecessor task;
- `webLink` encoded like URLEncoder (spaces as "+", "/" and ":" encoded);
- holidays written in the calendar, so GanttProject counts the same working days;
- bar color from the issue status (`gan/colors.py`: Jira status plus red); risk reasons in the task note;
- a "Stream created" baseline with the starting dates, to compare later versions against.
"""

from dataclasses import dataclass
from datetime import date

from lxml import etree

from jira_gantt.gan import columns
from jira_gantt.gan.render import TaskRenderer
from jira_gantt.models.stream import StreamDefinition
from jira_gantt.services.plan import Plan, PlanTask
from jira_gantt.workdays import WorkCalendar

GANTTPROJECT_VERSION = "3.4.3396"
DEFAULT_ROLE = "Default:1"
CREATION_BASELINE = "Stream created"
WEEK_BASELINE = "Week {year}-W{week:02d}"


def week_baseline(day: date) -> str:
    """The name of the weekly baseline of a day, e.g. "Week 2026-W43" (ISO week)."""
    year, week, _ = day.isocalendar()
    return WEEK_BASELINE.format(year=year, week=week)


def remove_baseline(project: etree._Element, name: str) -> bool:
    """Removes the baseline with that name (and `<previous>`, if it is left empty); False if there is none."""
    previous = project.find("previous")
    if previous is None:
        return False
    found = [baseline for baseline in previous.findall("previous-tasks") if baseline.get("name") == name]
    for baseline in found:
        previous.remove(baseline)
    if not len(previous):
        project.remove(previous)
    return bool(found)


DURATION_COLUMN = "tpd6"  # TaskDefaultColumn.DURATION
NOTES_COLUMN = "tpd15"  # TaskDefaultColumn.NOTES
RESOURCES_COLUMN = "tpd13"  # TaskDefaultColumn.RESOURCES: the resources allocated to the task
RESOURCES_FIELD = (RESOURCES_COLUMN, "Resources", 160)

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
    people: list[str] | None = None,
) -> GanDocument:
    """`people`: display names of everyone assignable in the projects, written as resources even if not allocated."""
    builder = _Builder(plan, stream, jira_url, calendar, people or [])
    return GanDocument(builder.build(version, created))


class _Builder:
    def __init__(
        self, plan: Plan, stream: StreamDefinition, jira_url: str, calendar: WorkCalendar, people: list[str]
    ) -> None:
        self.plan = plan
        self.stream = stream
        self.calendar = calendar
        self.columns = {name: f"tpc{i}" for i, (name, _) in enumerate(columns.JIRA_COLUMNS)}
        self.ids: dict[int, int] = {id(task): n for n, task in enumerate(plan.walk())}
        self.successors: dict[str, list[str]] = {}
        for link in plan.report.links:
            self.successors.setdefault(link.before, []).append(link.after)
        self.by_key = plan.by_key()
        self.issues = {t.issue.key: t.issue for t in plan.walk() if t.issue}
        self.jira_url = jira_url
        names = {t.issue.assignee for t in plan.walk() if t.issue and t.issue.assignee} | set(people)
        self.resources = {name: n for n, name in enumerate(sorted(names, key=str.casefold))}

    def build(self, version: int, created: date) -> etree._ElementTree:
        self.renderer = TaskRenderer(
            column_ids=self.columns,
            issues=self.issues,
            today=created,  # the "today" of colors and risks
            calendar=self.calendar,
            jira_url=self.jira_url,
            slug=self.stream.slug,
        )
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
        self._baselines(project, [CREATION_BASELINE, week_baseline(created)])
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
        visible = [  # the default order of the task table (decided with the user on 2026-11-04)
            (self.columns[columns.KEY], columns.KEY, 100),
            ("tpd3", "Name", 320),  # default columns need no taskproperty: GanttProject knows them
            (self.columns[columns.ASSIGNEE], columns.ASSIGNEE, 140),
            (DURATION_COLUMN, "Duration", 70),
            ("tpd5", "End date", 100),
            ("tpd4", "Begin date", 100),
            (self.columns[columns.STATUS], columns.STATUS, 110),
            (NOTES_COLUMN, "Notes", 200),
            RESOURCES_FIELD,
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

    def _baselines(self, project: etree._Element, names: list[str]) -> None:
        """Baselines with the current state of every task, as GanttProject saves them (HistorySaver)."""
        previous = etree.SubElement(project, "previous")
        for name in names:
            self._baseline(previous, name)

    def _baseline(self, previous: etree._Element, name: str) -> None:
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
        keys = self.successors.get(task.key, []) if task.key else []
        successors = [(self.ids[id(self.by_key[key])], 0) for key in keys]
        if task.next_segment is not None:
            successors.append((self.ids[id(task.next_segment)], task.lag))
        element = self.renderer.write(parent, task, self.ids[id(task)], successors)
        for child in task.children:
            self._task(element, child)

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
            issue = task.issue or task.owner
            if task.is_summary or not (issue and issue.assignee):
                continue
            etree.SubElement(
                allocations,
                "allocation",
                attrib={
                    "task-id": str(self.ids[id(task)]),
                    "resource-id": str(self.resources[issue.assignee]),
                    "function": DEFAULT_ROLE,
                    "responsible": "true",
                    "load": "100.0",
                },
            )


def add_view_column(project: etree._Element, field_id: str, name: str, width: int) -> bool:
    """Appends a column to the GanttProject task table (`<view id="gantt-chart">`) if it is not there yet."""
    view = project.find("view[@id='gantt-chart']")
    if view is None or view.find(f"field[@id='{field_id}']") is not None:
        return False
    order = max((int(f.get("order", "0")) for f in view.findall("field")), default=-1) + 1
    _insert_field(view, etree.Element("field", id=field_id, name=name, width=str(width), order=str(order)))
    return True


def set_view_columns(project: etree._Element, layout: list[tuple[str, int]]) -> None:
    """The GanttProject task table as given: the visible columns `(id, width)` in their order.

    Only the `<field>`s of `<view id="gantt-chart">` change; the options, `zooming-state` and the resource table stay.
    A column keeps the name it has in the file (GanttProject writes it in the language of its interface); a column
    shown for the first time is named after its custom column or its GanttProject default.
    """
    custom = {
        p.get("id", ""): p.get("name", "")
        for p in project.findall("tasks/taskproperties/taskproperty")
        if p.get("type") == "custom"
    }
    ids = [field_id for field_id, _ in layout]
    unknown = [i for i in ids if i not in custom and i not in columns.DEFAULT_COLUMNS]
    if unknown:
        raise ValueError(f"unknown columns: {', '.join(unknown)}")
    if len(set(ids)) != len(ids):
        raise ValueError("a column is listed twice")
    if "tpd3" not in ids:
        raise ValueError("the Name column cannot be hidden")
    view = project.find("view[@id='gantt-chart']")
    if view is None:
        view = etree.Element("view", id="gantt-chart")
        resources = project.find("view[@id='resource-table']")
        if resources is not None:
            resources.addprevious(view)
        else:
            project.append(view)
    names = {f.get("id", ""): f.get("name", "") for f in view.findall("field")}
    for old in view.findall("field"):
        view.remove(old)
    for order, (field_id, width) in enumerate(layout):
        name = names.get(field_id) or custom.get(field_id) or columns.DEFAULT_COLUMNS[field_id][0]
        _insert_field(
            view, etree.Element("field", id=field_id, name=name, width=str(max(int(width), 20)), order=str(order))
        )


def _insert_field(view: etree._Element, field: etree._Element) -> None:
    """After the last field, before the options: the order GanttProject writes them in."""
    fields = view.findall("field")
    if fields:
        fields[-1].addnext(field)
        return
    option = view.find("option")
    if option is not None:
        option.addprevious(field)
    else:
        view.append(field)
