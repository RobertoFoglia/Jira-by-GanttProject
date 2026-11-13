"""Progress report of a stream for project managers (`streams/<slug>/status-YYYY-MM-DD.md`).

From the latest version of the `.gan` and the Jira snapshot it was built with:
- issues that became ready in the current week;
- slips: tasks that now end later (or earlier) than in a baseline, by default the latest weekly one before this week;
- blocked, late, flagged, suspended and at-risk issues;
- what ends in the next two weeks;
- the risk metrics (`services/risk.py`): schedule index and forecast end per epic, chronic slips, critical path.
"""

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from jira_gantt.clock import ROME
from jira_gantt.config import Settings
from jira_gantt.gan import columns
from jira_gantt.gan.builder import week_baseline
from jira_gantt.gan.colors import BarStatus, bar_status, flag_note, risk_reasons
from jira_gantt.gan.reader import GanFile, GanTask, read_gan
from jira_gantt.gan.review import review_plan
from jira_gantt.models.jira import JiraIssue, Phase
from jira_gantt.models.snapshot import JiraSnapshot
from jira_gantt.services.plan import EstimateSource, PlanTask
from jira_gantt.services.report import render_template
from jira_gantt.services.risk import (
    ChronicSlip,
    ScheduleIndex,
    chronic_slips,
    critical_tasks,
    default_baseline,
    schedule_index,
)
from jira_gantt.services.streams import StreamError, StreamStore, VersionFiles, write_new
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
    snapshot_at: str = ""  # when Jira was read for this version, "YYYY-MM-DD HH:MM" (Rome time)
    total: int = 0
    ready: int = 0
    in_progress: int = 0
    to_do: int = 0
    ready_this_week: list[tuple[str, str, str]] = field(default_factory=list)
    slipped: list[tuple[str, str, str, str, int]] = field(default_factory=list)  # key, name, before, now, days
    pulled_in: list[tuple[str, str, str, str, int]] = field(default_factory=list)
    blocked: list[tuple[str, str, str]] = field(default_factory=list)
    suspended: list[tuple[str, str]] = field(default_factory=list)
    flagged: list[tuple[str, str, str]] = field(default_factory=list)  # key, name, flag note line
    at_risk: list[tuple[str, str, list[str]]] = field(default_factory=list)
    upcoming: list[tuple[str, str, str]] = field(default_factory=list)
    schedule: list[ScheduleIndex] = field(default_factory=list)  # the stream first, then each epic
    chronic: list[ChronicSlip] = field(default_factory=list)
    critical: list[tuple[str, str, str]] = field(default_factory=list)  # key, name, last day; by end date


@dataclass
class Attention:
    """What to check in a version: blocked or late issues, flagged issues and issues at risk, with the reasons."""

    red: list[tuple[str, str, str]] = field(default_factory=list)  # status, key, name
    at_risk: list[tuple[str, str, list[str]]] = field(default_factory=list)  # key, name, reasons
    flagged: list[tuple[str, str, str]] = field(default_factory=list)  # key, name, flag note line


@dataclass(frozen=True)
class StatusResult:
    path: str
    summary: StatusSummary
    latest: str = ""  # copy of the report in the stream folder, the one to read


def status_report(slug: str, *, settings: Settings, now: datetime, baseline: str | None = None) -> StatusResult:
    store = StreamStore(settings.streams_dir)
    definition = store.load(slug)
    version = store.latest(slug)
    gan = read_gan(version.gan)
    snapshot = JiraSnapshot.model_validate_json(version.snapshot.read_bytes()) if version.snapshot.exists() else None
    issues = {issue.key: issue for issue in snapshot.issues} if snapshot else {}
    today = now.date()
    calendar = WorkCalendar()
    reference = baseline or default_baseline(gan, today)
    if reference not in gan.baselines():
        raise StreamError(f"baseline '{reference}' not found in {version.gan.name}: {', '.join(gan.baselines())}")

    summary = StatusSummary(
        stream_name=definition.name,
        slug=slug,
        version=version.label,
        day=today,
        week=week_baseline(today).removeprefix("Week "),
        baseline=reference,
        snapshot_at=f"{snapshot.read_at.astimezone(ROME):%Y-%m-%d %H:%M}" if snapshot else "",
    )
    _collect(summary, gan, issues, gan.baseline(reference), today, calendar)
    summary.schedule = schedule_index(gan, reference, today, calendar)
    summary.chronic = chronic_slips(gan, calendar)
    critical = critical_tasks(gan, calendar)
    summary.critical = [
        (key, task.name, _last(calendar.add(task.start, task.duration), calendar))
        for key, task in sorted(gan.by_key().items(), key=lambda item: calendar.add(item[1].start, item[1].duration))
        if task.id in critical and not task.is_summary
    ]
    store.move_to_history(slug)
    path = store.next_status_report(slug, today)
    write_new(path, render_template("status_report.md.j2", summary).encode("utf-8"))
    return StatusResult(str(path), summary, str(store.publish_copy(slug, path, "status")))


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
        status, reasons = _check(gan, task, issue, issues, today, calendar)
        if status in (BarStatus.BLOCKED, BarStatus.LATE):
            summary.blocked.append((status.value, key, task.name))
        if line := flag_note(issue):
            summary.flagged.append((key, task.name, line))
        if issue.current_phase is Phase.SUSPENDED:
            since = issue.suspensions[-1].start.isoformat() if issue.suspensions else ""
            summary.suspended.append((key, f"{task.name} (since {since})" if since else task.name))
        if reasons:
            summary.at_risk.append((key, task.name, reasons))
        if not issue.is_done and today <= end <= horizon:
            summary.upcoming.append((key, task.name, _last(end, calendar)))
    summary.slipped.sort(key=lambda row: -row[4])
    summary.upcoming.sort(key=lambda row: row[2])


def attention(version: VersionFiles, today: date) -> Attention:
    """Blocked, late and at-risk issues of a version, from its `.gan` and its Jira snapshot."""
    found = Attention()
    if not version.snapshot.exists():
        return found
    gan = read_gan(version.gan)
    issues = _issues(version.snapshot.read_bytes())
    calendar = WorkCalendar()
    for key, task in gan.by_key().items():
        issue = issues.get(key)
        if issue is None:
            continue
        status, reasons = _check(gan, task, issue, issues, today, calendar)
        if status in (BarStatus.BLOCKED, BarStatus.LATE):
            found.red.append((status.value, key, task.name))
        if line := flag_note(issue):
            found.flagged.append((key, task.name, line))
        if reasons:
            found.at_risk.append((key, task.name, reasons))
    found.red.sort(key=lambda row: row[0] != BarStatus.BLOCKED.value)  # blocked first, then late
    return found


def _check(
    gan: GanFile, task: GanTask, issue: JiraIssue, issues: dict[str, JiraIssue], today: date, calendar: WorkCalendar
) -> tuple[BarStatus, list[str]]:
    """Bar status and at-risk reasons of a task, as the colors and notes of the `.gan` compute them."""
    proxy = PlanTask(
        name=task.name,
        issue=issue,
        start=task.start,
        duration=task.duration,
        complete=task.complete,
        review=review_plan(gan, task),
    )
    status = bar_status(proxy, issues, today, calendar)
    return status, risk_reasons(_with_source(proxy, gan, task), today, calendar)


def _with_source(proxy: PlanTask, gan: GanFile, task: GanTask) -> PlanTask:
    source = gan.value(task, columns.ESTIMATE_SOURCE)
    proxy.estimate_source = EstimateSource.OLD_NAMES.get(source, source)
    return proxy


def _issues(snapshot: bytes) -> dict[str, JiraIssue]:
    return {issue.key: issue for issue in JiraSnapshot.model_validate_json(snapshot).issues}


def _last(end: date, calendar: WorkCalendar) -> str:
    return calendar.previous_workday(end).isoformat()
