"""The global view of the viewer: every stream of the page in one Gantt, with all their resources.

It is made of the views of the streams (`services/view.py`), so nothing is read twice:
- each stream becomes a top-level row (a summary from the first start to the last end of its tasks, % complete
  weighted by duration, SPI and forecast end of the stream), with its tasks below it. Task ids are moved by an offset
  per stream, so they never collide, and so are parents, dependencies, baselines and allocations;
- columns are those of the first stream; the values of the others are matched by id for the GanttProject columns
  (`tpd*`: their names are in the language GanttProject had when it saved, "Nome" or "Name") and by name for the
  custom ones (their ids can differ between streams);
- baselines stay those of their stream (the same name has other dates in another stream): each covers the tasks of
  its stream and the stream row, spanning them; the page picks them stream by stream;
- resources are merged by name (the Jira display name): the load of a person is summed over the streams, day by day,
  so a person busy in two streams at once shows as overloaded.
"""

from datetime import date, timedelta

from jira_gantt.services.view import (
    GanttView,
    ViewAssignment,
    ViewBaseline,
    ViewColumn,
    ViewDependency,
    ViewHoliday,
    ViewResource,
    ViewTask,
    load_segments,
)
from jira_gantt.workdays import WorkCalendar

TITLE = "All streams"
STREAM_COLOR = "#CFD8DC"
_OFFSET = 1_000_000  # task ids of a .gan stay far below it


def global_view(views: list[GanttView]) -> GanttView:
    if not views:
        raise ValueError("no stream to show")
    calendar = WorkCalendar()
    columns = views[0].columns
    tasks: list[ViewTask] = []
    dependencies: list[ViewDependency] = []
    baselines: list[ViewBaseline] = []
    for n, view in enumerate(views):
        base = (n + 1) * _OFFSET

        def moved(task_id: int, base: int = base) -> int:
            return base + task_id + 1

        local = {column.name: column.id for column in view.columns if not column.id.startswith("tpd")}
        stream_tasks = [
            task.model_copy(
                update={
                    "id": moved(task.id),
                    "parent": base if task.parent is None else moved(task.parent),
                    "level": task.level + 1,
                    "stream": view.title,
                    "values": {c.id: task.values.get(_local_id(c.id, c.name, local), "") for c in columns},
                }
            )
            for task in view.tasks
        ]
        tasks.append(_stream_row(view, base, stream_tasks, columns, calendar))
        tasks.extend(stream_tasks)
        dependencies += [
            dep.model_copy(update={"predecessor": moved(dep.predecessor), "successor": moved(dep.successor)})
            for dep in view.dependencies
        ]
        for baseline in view.baselines:
            spans = {moved(task_id): span for task_id, span in baseline.tasks.items()}
            if spans:
                spans[base] = (min(s for s, _ in spans.values()), max(e for _, e in spans.values()))
            baselines.append(
                ViewBaseline(name=baseline.name, tasks=spans, stream=view.title, key=f"{n}:{baseline.name}")
            )
    holidays = {holiday.day: holiday for view in views for holiday in view.holidays}
    return GanttView(
        title=TITLE,
        slug=None,
        version="",
        file="",
        revision="|".join(view.revision for view in views),
        read_at="",
        today=views[0].today,
        start=min(view.start for view in views),
        end=max(view.end for view in views),
        columns=columns,
        tasks=tasks,
        dependencies=dependencies,
        baselines=baselines,
        holidays=[ViewHoliday(day=day, name=holidays[day].name) for day in sorted(holidays)],
        resources=_resources(views),
        schedule=f"{len(views)} stream{'s' if len(views) != 1 else ''}",
    )


def _local_id(column_id: str, name: str, custom: dict[str, str]) -> str:
    """The id of a column of the first stream in another one: the same for GanttProject columns, else by name."""
    return column_id if column_id.startswith("tpd") else custom.get(name, "")


def _stream_row(
    view: GanttView, base: int, tasks: list[ViewTask], columns: list[ViewColumn], calendar: WorkCalendar
) -> ViewTask:
    start = min((task.start for task in tasks), default=view.today)
    end = max((task.end for task in tasks), default=view.today)
    last = end - timedelta(days=1) if end > start else start
    work = [task for task in tasks if not task.summary and not task.milestone]
    weight = sum(task.duration for task in work)
    complete = round(sum(task.complete * task.duration for task in work) / weight) if weight else 0
    duration = calendar.count(start, end)
    values = {"tpd3": view.title, "tpd4": start.isoformat(), "tpd5": last.isoformat(), "tpd6": str(duration),
              "tpd7": f"{complete}%"}  # fmt: skip
    return ViewTask(
        id=base,
        name=view.title,
        key="",
        level=0,
        parent=None,
        summary=True,
        milestone=False,
        start=start,
        end=end,
        last=last,
        duration=duration,
        complete=complete,
        color=STREAM_COLOR,
        status_color=STREAM_COLOR,
        status="",
        phase="",
        assignee="",
        note=f"{view.title} {view.version}\n{view.file}",
        flag="",
        critical=any(task.critical for task in tasks),
        schedule=view.schedule,
        kind="stream",
        type_name="Stream",
        stream=view.title,
        values={c.id: values.get(c.id, "") for c in columns},
    )


def _resources(views: list[GanttView]) -> list[ViewResource]:
    """People by name, with their allocations in every stream and their load summed day by day."""
    assignments: dict[str, list[ViewAssignment]] = {}
    per_day: dict[str, dict[date, float]] = {}
    for n, view in enumerate(views):
        base = (n + 1) * _OFFSET
        for resource in view.resources:
            assignments.setdefault(resource.name, []).extend(
                a.model_copy(update={"task_id": base + a.task_id + 1}) for a in resource.assignments
            )
            days = per_day.setdefault(resource.name, {})
            for segment in resource.load:
                day = segment.start
                while day < segment.end:
                    days[day] = days.get(day, 0.0) + segment.percent
                    day += timedelta(days=1)
    found = []
    for i, name in enumerate(sorted(assignments, key=str.casefold)):
        load = load_segments(per_day[name])
        found.append(
            ViewResource(
                id=f"g{i}",
                name=name,
                assignments=assignments[name],
                load=load,
                peak=max((segment.percent for segment in load), default=0.0),
            )
        )
    return found
