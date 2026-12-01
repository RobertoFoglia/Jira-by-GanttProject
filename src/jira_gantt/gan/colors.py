"""Bar color from the issue status (the three Jira categories plus red), and risk reasons.

The first matching rule wins, in this order (see CLAUDE.md, "Bar colors"):
1. green: closed issue (always wins);
2. red, blocked: a "blocked" status, or an issue already in progress with an "is blocked by" link to an open issue
   of the stream (for a to-do issue that link is just the planning dependency);
3. red, late: the last day of the task falls after the Jira due date, or is already past;
4. orange, behind schedule: started (not in review), ending within 5 working days, and its % complete is more than
   15 points below the share of its working days already elapsed: it is going late, the risk must be managed;
5. purple: in review (test and validation); 6. blue: in progress; 7. grey: to do or suspended.

A flag on Jira (e.g. "Impediment") does not mean the issue stopped: it has no color, it goes into the note and the
viewer shows a red flag before the name.
Tasks without an issue, discarded issues and issues no longer in Jira: light grey.

The risk reasons (to estimate, Jira due date within 5 working days, behind schedule, in review for too long) go into
the task note; only "behind schedule" has its own color.

"Today" is the date of the version, not the clock: the same plan always gives the same colors.
"""

from datetime import date, timedelta
from enum import StrEnum
from typing import Final

from jira_gantt.models.jira import STARTED_PHASES, JiraIssue, Phase
from jira_gantt.services.plan import EstimateSource, PlanTask
from jira_gantt.services.review import review_window
from jira_gantt.workdays import WorkCalendar

AT_RISK_WORKDAYS: Final = 5
BEHIND_WORKDAYS: Final = 5  # orange when the end is this close...
BEHIND_POINTS: Final = 15  # ...and the % complete is this many points below the expected one
REVIEW_AGING_WORKDAYS: Final = 5  # in review for longer than this: a risk reason
BLOCKED_STATUS_WORDS: Final = ("blocked", "blocc", "imped")  # English and Italian status names
NO_LONGER_IN_JIRA: Final = "no longer in Jira"
REMOVED_FROM_PERIMETER: Final = "removed from perimeter"
# status prefixes written by `pull` for issues outside the stream (plus the old Italian one)
GONE_FROM_JIRA: Final = (NO_LONGER_IN_JIRA.lower(), REMOVED_FROM_PERIMETER, "non più in jira")
RISK_NOTE_TITLE: Final = "At risk"
FLAG_NOTE_TITLE: Final = "Flagged"
SUSPENDED_NOTE_TITLE: Final = "Suspended"


class BarStatus(StrEnum):
    DONE = "done"
    BLOCKED = "blocked"
    LATE = "late"
    BEHIND = "behind schedule"
    IN_REVIEW = "in review"
    IN_PROGRESS = "in progress"
    TO_DO = "to do"
    OUTSIDE_JIRA = "outside Jira"


PALETTE: Final = {
    BarStatus.DONE: "#43A047",
    BarStatus.BLOCKED: "#E53935",
    BarStatus.LATE: "#E53935",
    BarStatus.BEHIND: "#FB8C00",
    BarStatus.IN_REVIEW: "#8E24AA",
    BarStatus.IN_PROGRESS: "#1E88E5",
    BarStatus.TO_DO: "#9E9E9E",
    BarStatus.OUTSIDE_JIRA: "#CFD8DC",
}

# colors written by earlier versions of the application (by issue type, teal for in review): `pull` may recolor them
LEGACY_COLORS: Final = frozenset({"#7b1fa2", "#2e7d32", "#1565c0", "#64b5f6", "#9e9e9e", "#00897B"})
APPLICATION_COLORS: Final = frozenset(c.lower() for c in {*PALETTE.values(), *LEGACY_COLORS})

# red and orange are alerts (blocked, late, behind schedule): only the bar and the Jira ID show them
ALERT_COLORS: Final = frozenset(PALETTE[s].lower() for s in (BarStatus.BLOCKED, BarStatus.LATE, BarStatus.BEHIND))
_PHASE_STATUS: Final = {
    Phase.READY: BarStatus.DONE,
    Phase.RELEASED: BarStatus.DONE,
    Phase.DISCARDED: BarStatus.OUTSIDE_JIRA,
    Phase.IN_REVIEW: BarStatus.IN_REVIEW,
    Phase.IN_PROGRESS: BarStatus.IN_PROGRESS,
    Phase.SUSPENDED: BarStatus.TO_DO,
    Phase.TO_DO: BarStatus.TO_DO,
}


def status_color(color: str, phase: Phase | None) -> str:
    """The color of the status alone: the bar color, unless it is an alert (red or orange), which gives way to the
    color of the workflow phase. A color chosen by hand stays."""
    if color.lower() not in ALERT_COLORS:
        return color
    return PALETTE[_PHASE_STATUS[phase] if phase else BarStatus.TO_DO]


# (color, code, meaning), for the report legend
LEGEND: Final = (
    ("Green", PALETTE[BarStatus.DONE], "done"),
    ("Red", PALETTE[BarStatus.BLOCKED], "blocked, or late: ends after the Jira due date or should already be over"),
    ("Orange", PALETTE[BarStatus.BEHIND], "behind schedule: ends within 5 working days with too little % complete"),
    ("Purple", PALETTE[BarStatus.IN_REVIEW], "in review: test and validation"),
    ("Blue", PALETTE[BarStatus.IN_PROGRESS], "in progress"),
    ("Grey", PALETTE[BarStatus.TO_DO], "to do"),
    ("Light grey", PALETTE[BarStatus.OUTSIDE_JIRA], "group without an issue, or issue no longer in Jira"),
)


def bar_status(task: PlanTask, issues: dict[str, JiraIssue], today: date, calendar: WorkCalendar) -> BarStatus:
    issue = task.issue
    if issue is None or issue.status.lower().startswith(GONE_FROM_JIRA) or issue.current_phase is Phase.DISCARDED:
        return BarStatus.OUTSIDE_JIRA
    if issue.is_done:
        return BarStatus.DONE
    if _is_blocked(issue, issues):
        return BarStatus.BLOCKED
    if task.start is not None:
        last_day = _last_day(task.start, task.duration, calendar)
        if last_day < today or (issue.due_date is not None and last_day > issue.due_date):
            return BarStatus.LATE
    if behind(task, today, calendar) is not None:
        return BarStatus.BEHIND
    if issue.current_phase is Phase.IN_REVIEW:
        return BarStatus.IN_REVIEW
    if issue.current_phase in STARTED_PHASES:
        return BarStatus.IN_PROGRESS
    return BarStatus.TO_DO


def risk_reasons(task: PlanTask, today: date, calendar: WorkCalendar) -> list[str]:
    """Why an open task is at risk; an empty list if it is not (or if it is closed or has no issue)."""
    issue = task.issue
    if issue is None or issue.is_done:
        return []
    reasons = []
    if task.estimate_source == EstimateSource.TO_ESTIMATE:
        reasons.append("to estimate: there is no estimate on Jira, the 1-day duration is provisional")
    if issue.due_date is not None and issue.due_date >= today:
        workdays = calendar.count(today, issue.due_date + timedelta(days=1))
        if workdays <= AT_RISK_WORKDAYS:
            when = "today" if workdays <= 1 else f"in {workdays} working days, today included"
            reasons.append(f"Jira due date close: {issue.due_date.isoformat()} ({when})")
    if (progress := behind(task, today, calendar)) is not None and task.start is not None:
        last = _last_day(task.start, task.duration, calendar).isoformat()
        reasons.append(f"behind schedule: {progress[0]}% complete, {progress[1]}% expected by today, ends on {last}")
    if (age := review_age(task, today, calendar)) is not None and age > REVIEW_AGING_WORKDAYS:
        reasons.append(f"in test for {age} working days, since {testing_start(task, calendar)}")
    return reasons


def behind(task: PlanTask, today: date, calendar: WorkCalendar) -> tuple[int, int] | None:
    """(% complete, % expected by today) of a started open task ending within 5 working days and more than 15 points
    behind; None otherwise. Expected = working days before today / duration."""
    issue = task.issue
    if issue is None or issue.is_done or task.start is None or task.duration <= 0 or task.start > today:
        return None
    if issue.current_phase is Phase.IN_REVIEW:
        return None  # development is over: the test has its own risks (late, in test for too long)
    return _behind_by(task.start, task.duration, task.complete, today, calendar)


def _behind_by(
    start: date, duration: int, complete: int, today: date, calendar: WorkCalendar
) -> tuple[int, int] | None:
    last = _last_day(start, duration, calendar)
    if last < today or calendar.count(today, last + timedelta(days=1)) > BEHIND_WORKDAYS:
        return None  # already past: that is late, red
    expected = round(min(calendar.count(start, today), duration) * 100 / duration)
    return (complete, expected) if complete < expected - BEHIND_POINTS else None


def file_status(
    status: str, phase: Phase | None, start: date, duration: int, complete: int, today: date, calendar: WorkCalendar
) -> tuple[BarStatus, BarStatus]:
    """(bar, status underneath the alerts) of a task of a file outside the streams. A Status the workflow knows gives
    its phase, with the alerts of the issues from the dates: closed wins, then a blocked status, then late past the
    last day, then behind schedule while in progress. Without a known Status: from dates and % complete alone."""
    if phase is None and not any(word in status.lower() for word in BLOCKED_STATUS_WORDS):
        bar = progress_status(start, duration, complete, today, calendar)
        return bar, BarStatus.IN_PROGRESS if bar in (BarStatus.LATE, BarStatus.BEHIND) else bar  # started
    underneath = _PHASE_STATUS[phase] if phase else BarStatus.TO_DO
    if underneath in (BarStatus.DONE, BarStatus.OUTSIDE_JIRA):
        return underneath, underneath
    if any(word in status.lower() for word in BLOCKED_STATUS_WORDS):
        return BarStatus.BLOCKED, underneath
    if _last_day(start, duration, calendar) < today:
        return BarStatus.LATE, underneath
    if phase is Phase.IN_PROGRESS and duration > 0 and _behind_by(start, duration, complete, today, calendar):
        return BarStatus.BEHIND, underneath
    return underneath, underneath


def progress_status(start: date, duration: int, complete: int, today: date, calendar: WorkCalendar) -> BarStatus:
    """The status of a task without a Jira issue, from its dates and % complete alone, with the rules of the issues:
    done at 100%, late if its last day is past, to do before it starts, behind schedule or in progress after."""
    if complete >= 100:
        return BarStatus.DONE
    if _last_day(start, duration, calendar) < today:
        return BarStatus.LATE
    if start > today:
        return BarStatus.TO_DO
    if duration > 0 and _behind_by(start, duration, complete, today, calendar):
        return BarStatus.BEHIND
    return BarStatus.IN_PROGRESS


def testing_start(task: PlanTask, calendar: WorkCalendar) -> date | None:
    """When the test of an issue in review starts: its planned date ("Test planned on"), else the review start."""
    issue = task.issue
    if issue is None or issue.current_phase is not Phase.IN_REVIEW or issue.review_since is None:
        return None
    return review_window(issue.review_since, task.review, calendar).test_start


def review_age(task: PlanTask, today: date, calendar: WorkCalendar) -> int | None:
    """Working days the test has been going on (today excluded), or None if the issue is not in review. A test
    planned for later is a decision, not a risk: the waiting days do not count."""
    start = testing_start(task, calendar)
    return None if start is None else calendar.count(start, today)


def risk_note(reasons: list[str], today: date) -> str:
    """Text of the task note, recognisable by its first line (later versions can update it)."""
    return "\n".join([f"{RISK_NOTE_TITLE} (computed on {today.isoformat()}):", *(f"- {r}" for r in reasons)])


def flag_note(issue: JiraIssue) -> str | None:
    """The note line of an open flagged issue: flag value, since when, and the comment written with the flag."""
    if not issue.flag or issue.is_done:
        return None
    since = f" since {issue.flagged_at.isoformat()}" if issue.flagged_at else ""
    comment = f": {issue.flag_comment}" if issue.flag_comment else ""
    return f"{FLAG_NOTE_TITLE} ({issue.flag}){since}{comment}"


def suspension_notes(issue: JiraIssue) -> list[str]:
    """One note line per suspension: "Suspended since …" while it lasts, "Suspended … → …" once over."""
    lines = []
    for pause in issue.suspensions:
        if pause.end is None:
            lines.append(f"{SUSPENDED_NOTE_TITLE} since {pause.start.isoformat()}")
        else:
            lines.append(f"{SUSPENDED_NOTE_TITLE} {pause.start.isoformat()} → {pause.end.isoformat()}")
    return lines


def _is_blocked(issue: JiraIssue, issues: dict[str, JiraIssue]) -> bool:
    if any(word in issue.status.lower() for word in BLOCKED_STATUS_WORDS):
        return True
    if issue.current_phase not in STARTED_PHASES:
        return False  # to do: the "blocks" link is the normal finish-to-start dependency, already in the dates
    return any(key in issues and not issues[key].is_done for key in issue.blocked_by)


def _last_day(start: date, duration: int, calendar: WorkCalendar) -> date:
    """Last working day of the task: in GanttProject the end is exclusive."""
    if duration <= 0:
        return start
    return calendar.previous_workday(calendar.add(start, duration))
