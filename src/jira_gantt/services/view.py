"""What the browser viewer shows of a `.gan`: tasks, dependencies, baselines and calendar, read-only.

Dates are calendar dates; `end` is exclusive, like in GanttProject (the day after the last working day of the
task). `revision` changes whenever the file is saved or the link of the stream moves to a new version: the viewer
watches it to refresh.

Columns are those of the GanttProject task table (`<view id="gantt-chart">`: order, names and widths as the user left
them), followed by the other columns of the file, hidden. Every task carries the text of every column, as
GanttProject shows it: default columns (`tpd*`, `TaskDefaultColumn`) are computed, custom ones (`tpc*`) are read.
"""

from datetime import date, timedelta
from pathlib import Path

from pydantic import BaseModel

from jira_gantt.clock import ROME
from jira_gantt.gan import columns
from jira_gantt.gan.assignment import assignee_of
from jira_gantt.gan.reader import GanFile, GanTask, read_gan
from jira_gantt.models.snapshot import JiraSnapshot
from jira_gantt.services.targets import Target
from jira_gantt.workdays import WorkCalendar

_MARGIN_DAYS = 7
_PRIORITIES = {"3": "Lowest", "0": "Low", "1": "Normal", "2": "High", "4": "Highest"}
# TaskDefaultColumn of GanttProject: id → (name shown, width)
_DEFAULT_COLUMNS = {
    "tpd0": ("Type", 40),
    "tpd1": ("Priority", 70),
    "tpd2": ("Info", 40),
    "tpd3": ("Name", 320),
    "tpd4": ("Begin date", 100),
    "tpd5": ("End date", 100),
    "tpd6": ("Duration", 70),
    "tpd7": ("Completion", 80),
    "tpd8": ("Coordinator", 140),
    "tpd9": ("Predecessors", 110),
    "tpd10": ("ID", 50),
    "tpd11": ("Outline number", 90),
    "tpd13": ("Resources", 160),
    "tpd14": ("Color", 80),
    "tpd15": ("Notes", 200),
}


class ViewColumn(BaseModel):
    id: str
    name: str
    width: int
    visible: bool  # shown in the GanttProject table


class ViewTask(BaseModel):
    id: int
    name: str
    key: str
    level: int
    parent: int | None
    summary: bool
    milestone: bool
    start: date
    end: date  # exclusive
    last: date  # last working day (the start for a milestone)
    duration: int
    complete: int
    color: str
    status: str
    assignee: str
    note: str
    values: dict[str, str]  # column id → text shown


class ViewDependency(BaseModel):
    predecessor: int
    successor: int
    type: int  # 1 SS, 2 FS, 3 FF, 4 SF
    lag: int


class ViewBaseline(BaseModel):
    name: str
    tasks: dict[int, tuple[date, date]]  # task id → (start, exclusive end)


class ViewHoliday(BaseModel):
    day: date
    name: str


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


def revision(target: Target) -> str:
    """The resolved file with its modification time and size; "" if it cannot be read right now."""
    try:
        resolved = target.path.resolve(strict=True)
        stat = resolved.stat()
    except OSError:
        return ""
    return f"{resolved.name}:{stat.st_mtime_ns}:{stat.st_size}"


def gantt_view(target: Target, today: date) -> GanttView:
    resolved = target.path.resolve(strict=True)
    current = revision(target)
    gan = read_gan(resolved)
    calendar = WorkCalendar()
    table = _columns(gan)
    predecessors = _predecessors(gan)
    outline = _outline(gan.roots, "")
    tasks = [
        _task(gan, task, level, calendar, table, predecessors.get(task.id, []), outline[task.id])
        for task, level in _walk(gan.roots, 0)
    ]
    by_id = {task.id: task for task in gan.tasks()}
    baselines = [
        ViewBaseline(
            name=name,
            tasks={
                task_id: (start, calendar.add(start, duration))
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
    )


def _walk(tasks: list[GanTask], level: int) -> list[tuple[GanTask, int]]:
    found = []
    for task in tasks:
        found.append((task, level))
        found.extend(_walk(task.children, level + 1))
    return found


def _columns(gan: GanFile) -> list[ViewColumn]:
    """The columns of the GanttProject table in their order, then every other column of the file, hidden."""
    custom = {
        p.get("id", ""): p.get("name", "")
        for p in gan.project.findall("tasks/taskproperties/taskproperty")
        if p.get("type") == "custom"
    }
    fields = gan.project.findall("view[@id='gantt-chart']/field")
    fields.sort(key=lambda f: int(f.get("order", "0")))
    shown = [
        ViewColumn(
            id=f.get("id", ""),
            name=custom.get(f.get("id", "")) or f.get("name", "") or _DEFAULT_COLUMNS.get(f.get("id", ""), ("", 0))[0],
            width=int(f.get("width", "100")),
            visible=True,
        )
        for f in fields
        if f.get("id", "") in custom or f.get("id", "") in _DEFAULT_COLUMNS
    ]
    if not shown:  # a file without a saved view: GanttProject shows name, begin and end dates
        shown = [
            ViewColumn(id=i, name=_DEFAULT_COLUMNS[i][0], width=_DEFAULT_COLUMNS[i][1], visible=True)
            for i in ("tpd3", "tpd4", "tpd5")
        ]
    ids = {column.id for column in shown}
    hidden = [ViewColumn(id=i, name=name, width=140, visible=False) for i, name in custom.items() if i not in ids]
    hidden += [
        ViewColumn(id=i, name=name, width=width, visible=False)
        for i, (name, width) in _DEFAULT_COLUMNS.items()
        if i not in ids
    ]
    return shown + hidden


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
) -> ViewTask:
    milestone = task.element.get("meeting") == "true"
    end = task.start if milestone else calendar.add(task.start, task.duration)
    last = task.start if milestone or task.duration == 0 else calendar.previous_workday(end)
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
        color=task.color,
        status=gan.value(task, columns.STATUS),
        assignee=assignee_of(gan, task) or gan.value(task, columns.ASSIGNEE),
        note=note_text,
        values=values,
    )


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
