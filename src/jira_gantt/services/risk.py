"""Risk metrics of a `.gan`, for the progress report and the viewer: critical path, schedule index, chronic slips.

Only the `.gan` is read (dates, durations, % complete, dependencies, baselines): a task is closed when it is 100%
complete, as the application writes it for ready, released and discarded issues.

- **Critical path**: the open tasks without float. A backward pass from the end of the stream (the latest end of the
  open tasks) over the dependencies (FS, SS, FF, SF with their lag, in working days) gives each task its latest
  finish; float = latest finish − finish. A delay of a critical task moves the end of the stream. Dependencies on a
  summary apply to the tasks below it; a summary is critical when a task below it is.
- **Schedule index (SPI)**, per epic (top-level task) and for the whole stream, against a baseline: earned = % complete
  of the tasks, planned = the share of their baseline span already elapsed today, both weighted by the baseline
  duration; SPI = earned / planned (1 on plan, below 1 late). Forecast end = baseline start + baseline span / SPI,
  never before the end the Gantt plans for the open tasks.
  Tasks added after the baseline are not counted.
- **Chronic slips**: open issues whose end moved later in each of the last two (or more) "Week YYYY-Www" baselines and
  now; the working days lost over that run.
"""

import math
from dataclasses import dataclass
from datetime import date

from jira_gantt.gan.builder import CREATION_BASELINE, week_baseline
from jira_gantt.gan.reader import GanFile, GanTask
from jira_gantt.workdays import WorkCalendar

CHRONIC_WEEKS = 2  # consecutive weekly slips that make a slip chronic
WEEK_PREFIX = "Week "


@dataclass(frozen=True)
class ScheduleIndex:
    key: str  # Jira ID of the epic, "" for the stream or a group without an issue
    name: str
    earned: int  # % complete, weighted by the baseline duration
    planned: int  # % expected today by the baseline
    spi: float | None  # None when nothing was planned to be done yet
    forecast_end: date | None  # last working day, None without an SPI


@dataclass(frozen=True)
class ChronicSlip:
    key: str
    name: str
    weeks: int  # consecutive weeks in which the end moved later
    days_lost: int  # working days, from the end before the run to the end now


def is_open(task: GanTask) -> bool:
    return task.complete < 100


def leaves(task: GanTask) -> list[GanTask]:
    return [t for t in task.walk() if not t.is_summary]


def critical_tasks(gan: GanFile, calendar: WorkCalendar) -> set[int]:
    """Ids of the open tasks without float, and of the summaries above them."""
    open_leaves = [t for root in gan.roots for t in leaves(root) if is_open(t)]
    if not open_leaves:
        return set()
    origin = min(t.start for t in open_leaves)
    begin = {t.id: calendar.count(origin, t.start) for t in open_leaves}
    duration = {t.id: t.duration for t in open_leaves}
    finish = {i: begin[i] + duration[i] for i in begin}
    end = max(finish.values())
    by_id = gan.by_id()
    edges = [
        (p.id, s.id, int(d.get("type", "2")), int(d.get("difference", "0")))
        for task in gan.tasks()
        for d in task.element.findall("depend")
        if (successor := by_id.get(int(d.get("id", "-1")))) is not None
        for p in leaves(task)
        for s in leaves(successor)
        if p.id in finish and s.id in finish
    ]
    latest = dict.fromkeys(finish, end)
    for _ in range(len(edges) + 1):  # relax until stable (a cycle cannot loop forever)
        changed = False
        for p, s, kind, lag in edges:
            bound = _latest_finish(kind, lag, latest[s], duration[s], duration[p])
            if bound < latest[p]:
                latest[p], changed = bound, True
        if not changed:
            break
    critical = {i for i in finish if latest[i] - finish[i] <= 0}
    for task in gan.tasks():
        if task.is_summary and any(t.id in critical for t in task.walk()):
            critical.add(task.id)
    return critical


def _latest_finish(kind: int, lag: int, successor_finish: int, successor_days: int, own_days: int) -> int:
    """Latest finish of a predecessor allowed by one dependency (1 SS, 2 FS, 3 FF, 4 SF)."""
    successor_start = successor_finish - successor_days
    if kind == 1:
        return successor_start - lag + own_days
    if kind == 3:
        return successor_finish - lag
    if kind == 4:
        return successor_finish - lag + own_days
    return successor_start - lag


def schedule_index(gan: GanFile, baseline: str, today: date, calendar: WorkCalendar) -> list[ScheduleIndex]:
    """The stream first, then each epic (top-level task), against `baseline`."""
    planned = gan.baseline(baseline)
    rows = [_index("", gan.project.get("name", "") or "Stream", [t for r in gan.roots for t in leaves(r)], planned,
                   today, calendar)]  # fmt: skip
    rows += [_index(gan.key_of(root), root.name, leaves(root), planned, today, calendar) for root in gan.roots]
    return rows


def _index(
    key: str,
    name: str,
    tasks: list[GanTask],
    baseline: dict[int, tuple[date, int]],
    today: date,
    calendar: WorkCalendar,
) -> ScheduleIndex:
    counted = [(t, *baseline[t.id]) for t in tasks if t.id in baseline and baseline[t.id][1] > 0]
    weight = sum(days for _, _, days in counted)
    if not weight:
        return ScheduleIndex(key, name, 0, 0, None, None)
    earned = sum(t.complete * days for t, _, days in counted) / weight
    planned = sum(min(calendar.count(start, today), days) * 100 for _, start, days in counted) / weight
    spi = round(earned / planned, 2) if planned else None
    forecast = None
    if spi:
        first = min(start for _, start, _ in counted)
        span = calendar.count(first, max(calendar.add(start, days) for _, start, days in counted))
        forecast = calendar.previous_workday(calendar.add(first, math.ceil(span / spi)))
        planned_ends = [calendar.previous_workday(calendar.add(t.start, t.duration)) for t in tasks if is_open(t)]
        forecast = max([forecast, *planned_ends])  # never before the end the Gantt plans for the open work
    return ScheduleIndex(key, name, round(earned), round(planned), spi, forecast)


def chronic_slips(gan: GanFile, calendar: WorkCalendar) -> list[ChronicSlip]:
    """Open issues that slipped in each of the last weeks, the longest loss first."""
    weeks = sorted(name for name in gan.baselines() if name.startswith(WEEK_PREFIX))
    ends_by_week = [{i: calendar.add(start, days) for i, (start, days) in gan.baseline(w).items()} for w in weeks]
    found = []
    for key, task in gan.by_key().items():
        if not is_open(task):
            continue
        ends = [week[task.id] for week in ends_by_week if task.id in week]
        ends.append(calendar.add(task.start, task.duration))
        run = 0
        while run + 1 < len(ends) and ends[-1 - run] > ends[-2 - run]:
            run += 1
        if run >= CHRONIC_WEEKS:
            found.append(ChronicSlip(key, task.name, run, calendar.count(ends[-1 - run], ends[-1])))
    return sorted(found, key=lambda slip: -slip.days_lost)


def default_baseline(gan: GanFile, today: date) -> str:
    """The latest weekly baseline before this week, otherwise the creation one."""
    current = week_baseline(today)
    weekly = [name for name in gan.baselines() if name.startswith("Week ") and name < current]
    return weekly[-1] if weekly else CREATION_BASELINE
