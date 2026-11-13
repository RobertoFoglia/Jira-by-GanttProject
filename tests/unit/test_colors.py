from datetime import date

import pytest

from jira_gantt.gan.colors import PALETTE, BarStatus, bar_status, risk_note, risk_reasons
from jira_gantt.models.jira import IssueKind, JiraIssue, Phase, StatusCategory
from jira_gantt.services.plan import EstimateSource, PlanTask
from jira_gantt.workdays import WorkCalendar

TODAY = date(2026, 10, 22)  # Thursday
CAL = WorkCalendar()
STATUS_NAMES = {
    StatusCategory.NEW: "To Do",
    StatusCategory.IN_PROGRESS: "In Progress",
    StatusCategory.DONE: "Done",
}


def issue(
    key: str = "FD-1",
    category: StatusCategory = StatusCategory.NEW,
    *,
    status: str | None = None,
    due: date | None = None,
    blocked_by: list[str] | None = None,
) -> JiraIssue:
    return JiraIssue(
        key=key,
        kind=IssueKind.STORY,
        type_name="Story",
        summary=f"Summary {key}",
        status=status or STATUS_NAMES[category],
        status_category=category,
        due_date=due,
        blocked_by=blocked_by or [],
    )


def task(
    the_issue: JiraIssue | None,
    start: date = TODAY,
    duration: int = 2,
    source: str = EstimateSource.JIRA,
) -> PlanTask:
    return PlanTask(name="t", issue=the_issue, start=start, duration=duration, estimate_source=source)


def status_of(t: PlanTask, *others: JiraIssue) -> BarStatus:
    issues = {i.key: i for i in others}
    if t.issue:
        issues[t.issue.key] = t.issue
    return bar_status(t, issues, TODAY, CAL)


@pytest.mark.parametrize(
    ("category", "expected"),
    [
        (StatusCategory.NEW, BarStatus.TO_DO),
        (StatusCategory.IN_PROGRESS, BarStatus.IN_PROGRESS),
        (StatusCategory.DONE, BarStatus.DONE),
    ],
)
def test_status_category_gives_base_color(category: StatusCategory, expected: BarStatus) -> None:
    assert status_of(task(issue(category=category))) is expected


def test_done_wins_even_when_late() -> None:
    late = task(issue(category=StatusCategory.DONE, due=date(2026, 10, 1)), start=date(2026, 10, 5))
    assert status_of(late) is BarStatus.DONE


@pytest.mark.parametrize("name", ["Blocked", "Bloccato", "Impedito"])  # Jira data can be in any language
def test_blocked_status_name_wins_over_to_estimate(name: str) -> None:
    blocked = task(issue(category=StatusCategory.IN_PROGRESS, status=name), source=EstimateSource.TO_ESTIMATE)
    assert status_of(blocked) is BarStatus.BLOCKED


def test_in_progress_issue_blocked_by_open_issue() -> None:
    blocker = issue("FD-9", StatusCategory.IN_PROGRESS)
    waiting = task(issue(category=StatusCategory.IN_PROGRESS, blocked_by=["FD-9"]))
    assert status_of(waiting, blocker) is BarStatus.BLOCKED


def test_closed_or_external_blocker_does_not_block() -> None:
    closed = issue("FD-9", StatusCategory.DONE)
    assert status_of(task(issue(category=StatusCategory.IN_PROGRESS, blocked_by=["FD-9"])), closed) is (
        BarStatus.IN_PROGRESS
    )
    assert status_of(task(issue(category=StatusCategory.IN_PROGRESS, blocked_by=["OTHER-1"]))) is BarStatus.IN_PROGRESS


def test_to_do_issue_waiting_for_predecessor_is_not_blocked() -> None:
    blocker = issue("FD-9", StatusCategory.IN_PROGRESS)
    assert status_of(task(issue(blocked_by=["FD-9"])), blocker) is BarStatus.TO_DO


def test_late_when_last_day_after_jira_due_date() -> None:
    # starts Thursday 22, lasts 2 days: last day Friday 23
    assert status_of(task(issue(due=date(2026, 10, 22)))) is BarStatus.LATE
    assert status_of(task(issue(due=date(2026, 10, 23)))) is not BarStatus.LATE  # ends on the due date


def test_late_when_last_day_already_passed() -> None:
    assert status_of(task(issue(category=StatusCategory.IN_PROGRESS), start=date(2026, 10, 19))) is BarStatus.LATE


def test_at_risk_keeps_the_status_color() -> None:
    to_estimate = task(issue(category=StatusCategory.IN_PROGRESS), source=EstimateSource.TO_ESTIMATE)
    assert status_of(to_estimate) is BarStatus.IN_PROGRESS
    assert status_of(task(issue(due=date(2026, 10, 28)), duration=1)) is BarStatus.TO_DO


def test_risk_reason_to_estimate() -> None:
    reasons = risk_reasons(task(issue(), source=EstimateSource.TO_ESTIMATE), TODAY, CAL)
    assert len(reasons) == 1
    assert reasons[0].startswith("to estimate")


def test_risk_reason_due_within_five_workdays() -> None:
    soon = task(issue(due=date(2026, 10, 28)), duration=1)  # Thu 22 … Wed 28 = 5 working days
    later = task(issue(due=date(2026, 10, 29)), duration=1)  # 6 working days
    assert risk_reasons(soon, TODAY, CAL) == ["Jira due date close: 2026-10-28 (in 5 working days, today included)"]
    assert risk_reasons(later, TODAY, CAL) == []
    assert risk_reasons(task(issue(due=TODAY), duration=1), TODAY, CAL) == ["Jira due date close: 2026-10-22 (today)"]


def test_no_risk_for_done_issues_and_groups() -> None:
    done = task(issue(category=StatusCategory.DONE, due=TODAY), source=EstimateSource.TO_ESTIMATE)
    assert risk_reasons(done, TODAY, CAL) == []
    assert risk_reasons(task(None), TODAY, CAL) == []


def test_risk_note_lists_every_reason() -> None:
    note = risk_note(["first", "second"], TODAY)
    assert note == "At risk (computed on 2026-10-22):\n- first\n- second"


def test_group_and_gone_issue_are_outside_jira() -> None:
    assert status_of(task(None)) is BarStatus.OUTSIDE_JIRA
    for status in ("no longer in Jira (2026-10-22)", "non più in Jira (2026-10-22)"):  # also the old Italian one
        gone = issue(category=StatusCategory.IN_PROGRESS, status=status)
        assert status_of(task(gone)) is BarStatus.OUTSIDE_JIRA


def test_blocked_and_late_share_red_and_there_is_no_amber() -> None:
    assert PALETTE[BarStatus.BLOCKED] == PALETTE[BarStatus.LATE] == "#E53935"
    assert "#FB8C00" not in PALETTE.values()


def test_a_flag_keeps_the_status_color() -> None:
    """A flag (e.g. "Impedimento") does not mean the issue stopped: the viewer shows it before the name."""
    flagged = issue(category=StatusCategory.IN_PROGRESS)
    flagged.flag = "Impedimento"
    assert status_of(task(flagged)) is BarStatus.IN_PROGRESS


def test_in_review_is_teal_unless_late() -> None:
    review = issue(category=StatusCategory.IN_PROGRESS, status="Under Review")
    review.phase = Phase.IN_REVIEW
    assert status_of(task(review)) is BarStatus.IN_REVIEW
    assert PALETTE[BarStatus.IN_REVIEW] == "#00897B"
    review.due_date = date(2026, 10, 22)
    assert status_of(task(review, duration=3)) is BarStatus.LATE
