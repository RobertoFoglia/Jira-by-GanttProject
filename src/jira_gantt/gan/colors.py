"""Bar color from the issue status (the three Jira categories plus red), and risk reasons.

The first matching rule wins, in this order (see CLAUDE.md, "Bar colors"):
1. green: closed issue (always wins);
2. red, blocked: a "blocked" status, or an issue already in progress with an "is blocked by" link to an open issue
   of the stream (for a to-do issue that link is just the planning dependency);
3. red, late: the last day of the task falls after the Jira due date, or is already past;
4. teal: in review (test and validation); 5. blue: in progress; 6. grey: to do or suspended.

A flag on Jira (e.g. "Impediment") does not mean the issue stopped: it has no color, it goes into the note and the
viewer shows a red flag before the name.
Tasks without an issue, discarded issues and issues no longer in Jira: light grey.

"At risk" has no color: the reasons (to estimate, Jira due date within 5 working days) go into the task note, next to
the status color.

"Today" is the date of the version, not the clock: the same plan always gives the same colors.
"""

from datetime import date, timedelta
from enum import StrEnum
from typing import Final

from jira_gantt.models.jira import STARTED_PHASES, JiraIssue, Phase
from jira_gantt.services.plan import EstimateSource, PlanTask
from jira_gantt.workdays import WorkCalendar

AT_RISK_WORKDAYS: Final = 5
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
    IN_REVIEW = "in review"
    IN_PROGRESS = "in progress"
    TO_DO = "to do"
    OUTSIDE_JIRA = "outside Jira"


PALETTE: Final = {
    BarStatus.DONE: "#43A047",
    BarStatus.BLOCKED: "#E53935",
    BarStatus.LATE: "#E53935",
    BarStatus.IN_REVIEW: "#00897B",
    BarStatus.IN_PROGRESS: "#1E88E5",
    BarStatus.TO_DO: "#9E9E9E",
    BarStatus.OUTSIDE_JIRA: "#CFD8DC",
}

# colors written by earlier versions of the application (by issue type, amber for "at risk"): `pull` may recolor them
LEGACY_COLORS: Final = frozenset({"#7b1fa2", "#2e7d32", "#1565c0", "#64b5f6", "#9e9e9e", "#FB8C00"})
APPLICATION_COLORS: Final = frozenset(c.lower() for c in {*PALETTE.values(), *LEGACY_COLORS})

# (color, code, meaning), for the report legend
LEGEND: Final = (
    ("Green", PALETTE[BarStatus.DONE], "done"),
    ("Red", PALETTE[BarStatus.BLOCKED], "blocked, or late: ends after the Jira due date or should already be over"),
    ("Teal", PALETTE[BarStatus.IN_REVIEW], "in review: test and validation"),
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
    return reasons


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
