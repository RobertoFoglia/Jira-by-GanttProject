"""Progress report of a stream for project managers (`streams/<slug>/status-YYYY-MM-DD.md`).

From the latest version of the `.gan` and the Jira snapshot it was built with:
- issues that became ready in the current week;
- slips: tasks that now end later (or earlier) than in a baseline, by default the latest weekly one before this week;
- blocked, late, suspended and at-risk issues;
- what ends in the next two weeks.
"""

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path

from jira_gantt.config import Settings
from jira_gantt.gan import columns
from jira_gantt.gan.builder import CREATION_BASELINE, week_baseline
from jira_gantt.gan.colors import BarStatus, bar_status, risk_reasons
from jira_gantt.gan.reader import GanFile, GanTask, read_gan
from jira_gantt.models.jira import JiraIssue, Phase
from jira_gantt.models.snapshot import JiraSnapshot
from jira_gantt.services.plan import EstimateSource, PlanTask
from jira_gantt.services.report import render_template
from jira_gantt.services.streams import StreamError, StreamStore, write_new
from jira_gantt.workdays import WorkCalendar

UPCOMING_WORKDAYS = 10


@dataclass
class StatusSummary:
    stream_name: str
    slug: str
    version: str
    day: date
    week: str
    baseline: str
    total: int = 0
    ready: int = 0
    in_progress: int = 0
    to_do: int = 0
    ready_this_week: list[tuple[str, str, str]] = field(default_factory=list)
    slipped: list[tuple[str, str, str, str, int]] = field(default_factory=list)  # key, name, before, now, days
    pulled_in: list[tuple[str, str, str, str, int]] = field(default_factory=list)
    blocked: list[tuple[str, str, str]] = field(default_factory=list)
    suspended: list[tuple[str, str]] = field(default_factory=list)
    at_risk: list[tuple[str, str, list[str]]] = field(default_factory=list)
    upcoming: list[tuple[str, str, str]] = field(default_factory=list)


@dataclass(frozen=True)
class StatusResult:
    path: str
    summary: StatusSummary


def status_report(slug: str, *, settings: Settings, now: datetime, baseline: str | None = None) -> StatusResult:
    store = StreamStore(settings.streams_dir)
    definition = store.load(slug)
    version = store.latest(slug)
    gan = read_gan(version.gan)
    issues = _issues(version.snapshot.read_bytes()) if version.snapshot.exists() else {}
    today = now.date()
    calendar = WorkCalendar()
    reference = baseline or _default_baseline(gan, today)
    if reference not in gan.baselines():
        raise StreamError(f"baseline '{reference}' not found in {version.gan.name}: {', '.join(gan.baselines())}")

    summary = StatusSummary(
        stream_name=definition.name,
        slug=slug,
        version=version.label,
        day=today,
        week=week_baseline(today).removeprefix("Week "),
        baseline=reference,
    )
    _collect(summary, gan, issues, gan.baseline(reference), today, calendar)
    path = _next_path(store, slug, today)
    write_new(path, render_template("status_report.md.j2", summary).encode("utf-8"))
    return StatusResult(str(path), summary)


def _collect(
    summary: StatusSummary,
    gan: GanFile,
    issues: dict[str, JiraIssue],
    reference: dict[int, tuple[date, int]],
    today: date,
    calendar: WorkCalendar,
) -> None:
    week_start = today - timedelta(days=today.weekday())
    horizon = calendar.add(today, UPCOMING_WORKDAYS)
    for key, task in gan.by_key().items():
        issue = issues.get(key)
        if issue is None:
            continue
        summary.total += 1
        if issue.is_ready:
            summary.ready += 1
        elif issue.current_phase in (Phase.IN_PROGRESS, Phase.IN_REVIEW):
            summary.in_progress += 1
        elif not issue.is_done:
            summary.to_do += 1
        end = calendar.add(task.start, task.duration)
        if issue.ready_at and issue.ready_at >= week_start:
            summary.ready_this_week.append((key, task.name, issue.ready_at.isoformat()))
        if task.id in reference and not issue.is_done:
            start, duration = reference[task.id]
            before = calendar.add(start, duration)
            if before != end:
                days = calendar.count(min(before, end), max(before, end))
                row = (key, task.name, _last(before, calendar), _last(end, calendar), days)
                (summary.slipped if end > before else summary.pulled_in).append(row)
        proxy = PlanTask(name=task.name, issue=issue, start=task.start, duration=task.duration)
        status = bar_status(proxy, issues, today, calendar)
        if status in (BarStatus.BLOCKED, BarStatus.LATE):
            summary.blocked.append((status.value, key, task.name))
        if issue.current_phase is Phase.SUSPENDED:
            since = issue.suspensions[-1].start.isoformat() if issue.suspensions else ""
            summary.suspended.append((key, f"{task.name} (since {since})" if since else task.name))
        if reasons := risk_reasons(_with_source(proxy, gan, task), today, calendar):
            summary.at_risk.append((key, task.name, reasons))
        if not issue.is_done and today <= end <= horizon:
            summary.upcoming.append((key, task.name, _last(end, calendar)))
    summary.slipped.sort(key=lambda row: -row[4])
    summary.upcoming.sort(key=lambda row: row[2])


def _with_source(proxy: PlanTask, gan: GanFile, task: GanTask) -> PlanTask:
    source = gan.value(task, columns.ESTIMATE_SOURCE)
    proxy.estimate_source = EstimateSource.OLD_NAMES.get(source, source)
    return proxy


def _default_baseline(gan: GanFile, today: date) -> str:
    """The latest weekly baseline before this week, otherwise the creation one."""
    current = week_baseline(today)
    weekly = [name for name in gan.baselines() if name.startswith("Week ") and name < current]
    return weekly[-1] if weekly else CREATION_BASELINE


def _issues(snapshot: bytes) -> dict[str, JiraIssue]:
    return {issue.key: issue for issue in JiraSnapshot.model_validate_json(snapshot).issues}


def _last(end: date, calendar: WorkCalendar) -> str:
    return calendar.previous_workday(end).isoformat()


def _next_path(store: StreamStore, slug: str, day: date) -> Path:
    directory = store.directory(slug)
    n = 1
    while True:
        path = directory / f"status-{day.isoformat()}{'' if n == 1 else f'-{n}'}.md"
        if not path.exists():
            return path
        n += 1
