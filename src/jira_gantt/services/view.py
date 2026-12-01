"""What the browser viewer shows of a `.gan`: tasks, dependencies, baselines and calendar, read-only.

Dates are calendar dates; `end` is exclusive: the calendar day after the last working day of the task, so a bar
ending on a Friday stops there and never covers the weekend (GanttProject's own exclusive end, the next working day,
would draw it until Sunday). `revision` changes whenever the file is saved or the link of the stream moves to a new
version: the viewer watches it to refresh.

Columns are those of the GanttProject task table (`<view id="gantt-chart">`: order, names and widths as the user left
them), followed by the other columns of the file, hidden. Every task carries the text of every column, as
GanttProject shows it: default columns (`tpd*`, `TaskDefaultColumn`) are computed, custom ones (`tpc*`) are read.
Each column has a kind (text, int, double, date, percent): the page sorts and filters by it.

Resources are those of the file, with their allocations and their load per working day, like the Resources chart of
GanttProject: the `load` (%) of each allocation, summed over the tasks that carry work (summaries would count twice,
milestones last no time). Weekends and holidays carry no load.

Every task carries the workflow phase of its status (from the stream workflow), so the page can hide closed issues
or show only those in review, and the flag line of its note, shown as a red flag before the name.

A file outside the streams (planned by hand, e.g. in a folder) is colored from the Status of each task, when the
default workflow knows it, and otherwise from its dates and % complete, with the alerts of the issues (`file_status`):
the application never wrote its colors, which may mean something else, such as a level of the tree.
"""

from datetime import date, timedelta
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from jira_gantt.clock import ROME
from jira_gantt.gan import columns
from jira_gantt.gan.assignment import assignee_of
from jira_gantt.gan.colors import FLAG_NOTE_TITLE, PALETTE, BarStatus, file_status, status_color
from jira_gantt.gan.reader import GanFile, GanTask, read_gan
from jira_gantt.gan.review import review_plan, task_window
from jira_gantt.models.jira import Phase
from jira_gantt.models.snapshot import JiraSnapshot
from jira_gantt.models.workflow import Workflow
from jira_gantt.services.risk import critical_tasks, default_baseline, schedule_index
from jira_gantt.services.targets import Target
from jira_gantt.workdays import WorkCalendar

_MARGIN_DAYS = 7
_STREAM = -1  # key of the whole stream in the schedule texts (task ids are never negative)
_PRIORITIES = {"3": "Lowest", "0": "Low", "1": "Normal", "2": "High", "4": "Highest"}
Kind = Literal["text", "int", "double", "date", "percent"]
_DEFAULT_KINDS: dict[str, Kind] = {"tpd4": "date", "tpd5": "date", "tpd6": "int", "tpd7": "percent", "tpd10": "int"}
_VALUE_KINDS: dict[str, Kind] = {"int": "int", "double": "double", "date": "date"}  # .gan valuetype → kind


class ViewColumn(BaseModel):
    id: str
    name: str
    width: int
    visible: bool  # shown in the GanttProject table
    kind: Kind = "text"


class ViewTest(BaseModel):
    """The parts of the bar of an issue in review (`services/review.py`); ends are exclusive calendar days."""

    dev_end: date  # development: from the task start to here
    test_start: date  # the wait for the test, if any, from dev_end to here
    test_end: date
    planned: str  # "Test planned on", as written in the .gan, or ""
    days: int


class ViewTask(BaseModel):
    id: int
    name: str
    key: str
    level: int
    parent: int | None
    summary: bool
    milestone: bool
    start: date
    end: date  # exclusive: the day after the last working day (never a Monday after a weekend)
    last: date  # last working day (the start for a milestone)
    duration: int
    complete: int
    color: str  # the bar color: red or orange when blocked, late or behind schedule
    status_color: str = ""  # the color of the status alone, without the alerts (`gan/colors.py`, `status_color`)
    status: str
    phase: str  # the workflow phase of the status ("ready", "released"…), "" for tasks without a known status
    assignee: str
    note: str
    flag: str  # the "Flagged (…)" line of the note while the issue is flagged on Jira, otherwise ""
    critical: bool = False  # open task without float, or a summary above one (`services/risk.py`)
    schedule: str = ""  # on epics: "SPI 0.82 · forecast end 2026-12-18" against the default baseline
    test: ViewTest | None = None  # an issue in review: development, wait for the test, test
    kind: str = ""  # Jira issue type, for its icon: epic, story, task, subtask, bug; "" without an issue
    type_name: str = ""  # the type as Jira names it ("Storia", "Bug"…)
    stream: str = ""  # in the global view (`services/global_view.py`): the name of the stream of the task
    values: dict[str, str]  # column id → text shown


class ViewDependency(BaseModel):
    predecessor: int
    successor: int
    type: int  # 1 SS, 2 FS, 3 FF, 4 SF
    lag: int


class ViewBaseline(BaseModel):
    name: str
    tasks: dict[int, tuple[date, date]]  # task id → (start, exclusive end)
    stream: str = ""  # in the global view: the stream the baseline belongs to
    key: str = ""  # in the global view: unique among the baselines of every stream ("" = the name)


class ViewHoliday(BaseModel):
    day: date
    name: str


class ViewAssignment(BaseModel):
    task_id: int
    load: float  # % of the resource's time
    responsible: bool


class ViewLoad(BaseModel):
    start: date
    end: date  # exclusive
    percent: float


class ViewResource(BaseModel):
    id: str
    name: str
    assignments: list[ViewAssignment]
    load: list[ViewLoad]  # consecutive working days with the same load
    peak: float


class GanttView(BaseModel):
    title: str
    slug: str | None
    version: str
    file: str
    revision: str
    read_at: str  # when Jira was read for this version, "YYYY-MM-DD HH:MM", or ""
    today: date
    start: date
    end: date
    columns: list[ViewColumn]
    tasks: list[ViewTask]
    dependencies: list[ViewDependency]
    baselines: list[ViewBaseline]
    holidays: list[ViewHoliday]
    resources: list[ViewResource]
    schedule: str = ""  # the whole stream: "SPI 0.82 · forecast end 2026-12-18 (against "Week 2026-W45")"


def revision(target: Target) -> str:
    """The resolved file with its modification time and size; "" if it cannot be read right now."""
    try:
        resolved = target.path.resolve(strict=True)
        stat = resolved.stat()
    except OSError:
        return ""
    return f"{resolved.name}:{stat.st_mtime_ns}:{stat.st_size}"


def gantt_view(target: Target, today: date, workflow: Workflow | None = None) -> GanttView:
    resolved = target.path.resolve(strict=True)
    current = revision(target)
    gan = read_gan(resolved)
    calendar = WorkCalendar()
    table = _columns(gan)
    predecessors = _predecessors(gan)
    outline = _outline(gan.roots, "")
    # a file outside the streams: its colors were not written by the application, they follow dates and % complete
    progress = None if target.in_stream else today
    tasks = [
        _task(
            gan,
            task,
            level,
            calendar,
            table,
            predecessors.get(task.id, []),
            outline[task.id],
            workflow or Workflow(),
            progress,
        )
        for task, level in _walk(gan.roots, 0)
    ]
    critical = critical_tasks(gan, calendar)
    schedule = _schedule(gan, today, calendar)
    for view_task in tasks:
        view_task.critical = view_task.id in critical
        view_task.schedule = schedule.get(view_task.id, "")
    by_id = {task.id: task for task in gan.tasks()}
    baselines = [
        ViewBaseline(
            name=name,
            tasks={
                task_id: _span(start, duration, calendar)
                for task_id, (start, duration) in gan.baseline(name).items()
                if task_id in by_id
            },
        )
        for name in gan.baselines()
    ]
    days = [day for task in tasks for day in (task.start, task.end)]
    days += [day for baseline in baselines for span in baseline.tasks.values() for day in span]
    start = min([*days, today]) - timedelta(days=_MARGIN_DAYS)
    end = max([*days, today]) + timedelta(days=_MARGIN_DAYS)
    return GanttView(
        title=gan.project.get("name", "") or resolved.stem,
        slug=target.slug,
        version=target.version,
        file=str(target.path),
        revision=current,
        read_at=_read_at(resolved),
        today=today,
        start=start,
        end=end,
        columns=table,
        tasks=tasks,
        dependencies=_dependencies(gan),
        baselines=baselines,
        holidays=[ViewHoliday(day=day, name=name) for day, name in calendar.holidays_between(start, end)],
        resources=_resources(gan, calendar),
        schedule=schedule.get(_STREAM, ""),
    )


def _schedule(gan: GanFile, today: date, calendar: WorkCalendar) -> dict[int, str]:
    """SPI and forecast end by epic id (`_STREAM` for the whole stream), against the baseline of the status report."""
    reference = default_baseline(gan, today)
    if reference not in gan.baselines():
        return {}
    stream, *epics = schedule_index(gan, reference, today, calendar)
    texts = {}
    for row, task_id in [(stream, _STREAM), *zip(epics, (root.id for root in gan.roots), strict=True)]:
        if row.spi is not None:
            forecast = f" · forecast end {row.forecast_end.isoformat()}" if row.forecast_end else ""
            texts[task_id] = f"SPI {row.spi:.2f}{forecast}"
    if _STREAM in texts:
        texts[_STREAM] += f' (against "{reference}")'
    return texts


def _walk(tasks: list[GanTask], level: int) -> list[tuple[GanTask, int]]:
    found = []
    for task in tasks:
        found.append((task, level))
        found.extend(_walk(task.children, level + 1))
    return found


def _columns(gan: GanFile) -> list[ViewColumn]:
    """The columns of the GanttProject table in their order, then every other column of the file, hidden."""
    properties = [p for p in gan.project.findall("tasks/taskproperties/taskproperty") if p.get("type") == "custom"]
    custom = {p.get("id", ""): p.get("name", "") for p in properties}
    kinds = {p.get("id", ""): _VALUE_KINDS.get(p.get("valuetype", ""), "text") for p in properties} | _DEFAULT_KINDS
    fields = gan.project.findall("view[@id='gantt-chart']/field")
    fields.sort(key=lambda f: int(f.get("order", "0")))
    shown = [
        ViewColumn(
            id=f.get("id", ""),
            name=custom.get(f.get("id", "")) or f.get("name", "") or _default_name(f.get("id", "")),
            width=int(f.get("width", "100")),
            visible=True,
            kind=kinds.get(f.get("id", ""), "text"),
        )
        for f in fields
        if f.get("id", "") in custom or f.get("id", "") in columns.DEFAULT_COLUMNS
    ]
    if not shown:  # a file without a saved view: GanttProject shows name, begin and end dates
        shown = [
            ViewColumn(
                id=i,
                name=_default_name(i),
                width=columns.DEFAULT_COLUMNS[i][1],
                visible=True,
                kind=kinds.get(i, "text"),
            )
            for i in ("tpd3", "tpd4", "tpd5")
        ]
    ids = {column.id for column in shown}
    hidden = [
        ViewColumn(id=i, name=name, width=140, visible=False, kind=kinds[i])
        for i, name in custom.items()
        if i not in ids
    ]
    hidden += [
        ViewColumn(id=i, name=name, width=width, visible=False, kind=kinds.get(i, "text"))
        for i, (name, width) in columns.DEFAULT_COLUMNS.items()
        if i not in ids
    ]
    return shown + hidden


def _default_name(column_id: str) -> str:
    return columns.DEFAULT_COLUMNS.get(column_id, ("", 0))[0]


def _predecessors(gan: GanFile) -> dict[int, list[int]]:
    found: dict[int, list[int]] = {}
    for task in gan.tasks():
        for depend in task.element.findall("depend"):
            found.setdefault(int(depend.get("id", "0")), []).append(task.id)
    return found


def _outline(tasks: list[GanTask], prefix: str) -> dict[int, str]:
    numbers: dict[int, str] = {}
    for n, task in enumerate(tasks, start=1):
        number = f"{prefix}{n}"
        numbers[task.id] = number
        numbers.update(_outline(task.children, f"{number}."))
    return numbers


def _task(
    gan: GanFile,
    task: GanTask,
    level: int,
    calendar: WorkCalendar,
    table: list[ViewColumn],
    predecessors: list[int],
    outline: str,
    workflow: Workflow,
    progress: date | None = None,  # today, for a file outside the streams: colors from dates and % complete
) -> ViewTask:
    milestone = task.element.get("meeting") == "true"
    start, end = _span(task.start, 0 if milestone else task.duration, calendar)
    last = task.start if start == end else end - timedelta(days=1)
    note = task.note
    note_text = "\n\n".join(part for part in (note.user_text, "\n".join(note.app_lines)) if part)
    resources = _allocated(gan, task)
    defaults = {
        "tpd0": "milestone" if milestone else "summary" if task.is_summary else "task",
        "tpd1": _PRIORITIES.get(task.element.get("priority", "1"), ""),
        "tpd2": "",
        "tpd3": task.name,
        "tpd4": task.start.isoformat(),
        "tpd5": last.isoformat(),
        "tpd6": str(task.duration),
        "tpd7": f"{task.complete}%",
        "tpd8": resources[0] if resources else "",
        "tpd9": ", ".join(str(p) for p in predecessors),
        "tpd10": str(task.id),
        "tpd11": outline,
        "tpd13": ", ".join(resources),
        "tpd14": task.color,
        "tpd15": note_text,
    }
    custom = {p.get("taskproperty-id", ""): p.get("value", "") for p in task.element.findall("customproperty")}
    values = {column.id: defaults.get(column.id, custom.get(column.id, "")) for column in table}
    phase = workflow.mapped_phase(gan.value(task, columns.STATUS))
    color, status = task.color, status_color(task.color, phase)
    if progress is not None:
        duration = 0 if milestone else task.duration
        bar, underneath = file_status(
            gan.value(task, columns.STATUS), phase, task.start, duration, task.complete, progress, calendar
        )
        color, status = PALETTE[bar], PALETTE[underneath]
        phase = phase or _PROGRESS_PHASES[underneath]
    return ViewTask(
        id=task.id,
        name=task.name,
        key=gan.key_of(task) or gan.value(task, columns.SEGMENT_OF),
        level=level,
        parent=task.parent.id if task.parent else None,
        summary=task.is_summary,
        milestone=milestone,
        start=task.start,
        end=end,
        last=last,
        duration=task.duration,
        complete=task.complete,
        color=color,
        status_color=status,
        status=gan.value(task, columns.STATUS),
        phase=str(phase or ""),
        assignee=assignee_of(gan, task) or gan.value(task, columns.ASSIGNEE),
        note=note_text,
        flag=next((line for line in note.app_lines if line.startswith(FLAG_NOTE_TITLE)), ""),
        values=values,
        test=_test(gan, task, phase is Phase.IN_REVIEW and not task.is_summary, calendar),
        kind=_kind(gan.value(task, columns.TYPE)) if gan.key_of(task) else "",
        type_name=gan.value(task, columns.TYPE),
    )


# the phase of a task without a Jira issue, from its status by dates and % complete (the To do filter uses it)
_PROGRESS_PHASES = {BarStatus.DONE: Phase.READY, BarStatus.IN_PROGRESS: Phase.IN_PROGRESS, BarStatus.TO_DO: Phase.TO_DO}


# Jira type names in any language (the Type column holds the name, as Jira gives it); any other type is a task
_KINDS = {
    "epic": {"epic", "epica"},
    "story": {"story", "storia", "user story"},
    "subtask": {"sub-task", "subtask", "sub task", "sottoattività", "sotto-attività", "sotto-task", "sottotask"},
    "bug": {"bug", "difetto", "anomalia", "defect"},
}


def _kind(type_name: str) -> str:
    name = type_name.strip().casefold()
    return next((kind for kind, names in _KINDS.items() if name in names), "task")


def _test(gan: GanFile, task: GanTask, in_review: bool, calendar: WorkCalendar) -> ViewTest | None:
    window = task_window(gan, task, in_review, calendar)
    if window is None:
        return None

    def day_after(end: date) -> date:  # the exclusive end of the view: the day after the last working day
        return calendar.previous_workday(end) + timedelta(days=1)

    return ViewTest(
        dev_end=day_after(window.dev_end),
        test_start=window.test_start,
        test_end=day_after(window.test_end),
        planned=gan.value(task, columns.TEST_PLANNED_ON),
        days=review_plan(gan, task).days,
    )


def _span(start: date, duration: int, calendar: WorkCalendar) -> tuple[date, date]:
    """(start, exclusive end) of `duration` working days from `start`: the end is the day after the last working day."""
    if duration <= 0:
        return start, start
    return start, calendar.previous_workday(calendar.add(start, duration)) + timedelta(days=1)


def _allocated(gan: GanFile, task: GanTask) -> list[str]:
    """Names of the resources allocated to the task, the responsible one first."""
    names = {r.get("id", ""): r.get("name", "") for r in gan.project.iter("resource")}
    allocations = [a for a in gan.project.iter("allocation") if a.get("task-id") == str(task.id)]
    allocations.sort(key=lambda a: a.get("responsible") != "true")
    return [names[a.get("resource-id", "")] for a in allocations if a.get("resource-id", "") in names]


def _dependencies(gan: GanFile) -> list[ViewDependency]:
    return [
        ViewDependency(
            predecessor=task.id,
            successor=int(depend.get("id", "0")),
            type=int(depend.get("type", "2")),
            lag=int(depend.get("difference", "0")),
        )
        for task in gan.tasks()
        for depend in task.element.findall("depend")
    ]


def _read_at(gan_path: Path) -> str:
    snapshot = gan_path.with_name(gan_path.name.removesuffix(".gan") + ".export.json")
    if not snapshot.exists():
        return ""
    read_at = JiraSnapshot.model_validate_json(snapshot.read_bytes()).read_at
    return f"{read_at.astimezone(ROME):%Y-%m-%d %H:%M}"


def _resources(gan: GanFile, calendar: WorkCalendar) -> list[ViewResource]:
    tasks = gan.by_id()
    allocations: dict[str, list[ViewAssignment]] = {}
    for allocation in gan.project.iter("allocation"):
        task_id = int(allocation.get("task-id", "-1"))
        if task_id in tasks:
            allocations.setdefault(allocation.get("resource-id", ""), []).append(
                ViewAssignment(
                    task_id=task_id,
                    load=float(allocation.get("load", "100")),
                    responsible=allocation.get("responsible") == "true",
                )
            )
    found = []
    for resource in gan.project.iter("resource"):
        resource_id = resource.get("id", "")
        assignments = allocations.get(resource_id, [])
        load = _load(assignments, tasks, calendar)
        found.append(
            ViewResource(
                id=resource_id,
                name=resource.get("name", ""),
                assignments=assignments,
                load=load,
                peak=max((segment.percent for segment in load), default=0.0),
            )
        )
    return found


def _load(assignments: list[ViewAssignment], tasks: dict[int, GanTask], calendar: WorkCalendar) -> list[ViewLoad]:
    """Load per working day, merged into segments of consecutive days with the same load."""
    per_day: dict[date, float] = {}
    for assignment in assignments:
        task = tasks[assignment.task_id]
        if task.is_summary or task.element.get("meeting") == "true":
            continue
        day, counted = task.start, 0
        while counted < task.duration:
            if calendar.is_workday(day):
                per_day[day] = per_day.get(day, 0.0) + assignment.load
                counted += 1
            day += timedelta(days=1)
    return load_segments(per_day)


def load_segments(per_day: dict[date, float]) -> list[ViewLoad]:
    """The load per day as segments of consecutive days with the same load."""
    segments: list[ViewLoad] = []
    for day in sorted(per_day):
        last = segments[-1] if segments else None
        if last is not None and last.end == day and last.percent == per_day[day]:
            last.end = day + timedelta(days=1)
        else:
            segments.append(ViewLoad(start=day, end=day + timedelta(days=1), percent=per_day[day]))
    return segments
