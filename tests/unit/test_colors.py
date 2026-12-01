from datetime import date

import pytest

from jira_gantt.gan.colors import (
    PALETTE,
    BarStatus,
    bar_status,
    behind,
    file_status,
    progress_status,
    review_age,
    risk_note,
    risk_reasons,
    status_color,
)
from jira_gantt.models.jira import IssueKind, JiraIssue, Phase, StatusCategory
from jira_gantt.services.plan import EstimateSource, PlanTask
from jira_gantt.services.review import ReviewPlan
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


def test_blocked_and_late_share_red() -> None:
    assert PALETTE[BarStatus.BLOCKED] == PALETTE[BarStatus.LATE] == "#E53935"


def test_a_flag_keeps_the_status_color() -> None:
    """A flag (e.g. "Impedimento") does not mean the issue stopped: the viewer shows it before the name."""
    flagged = issue(category=StatusCategory.IN_PROGRESS)
    flagged.flag = "Impedimento"
    assert status_of(task(flagged)) is BarStatus.IN_PROGRESS


def test_in_review_is_purple_unless_late() -> None:
    review = issue(category=StatusCategory.IN_PROGRESS, status="Under Review")
    review.phase = Phase.IN_REVIEW
    assert status_of(task(review, duration=20)) is BarStatus.IN_REVIEW
    assert PALETTE[BarStatus.IN_REVIEW] == "#8E24AA"
    review.due_date = date(2026, 10, 22)
    assert status_of(task(review, duration=3)) is BarStatus.LATE


def started(complete: int, *, days_ago: int = 6, duration: int = 8) -> PlanTask:
    """An in-progress task started `days_ago` working days before TODAY (2026-10-22, a Thursday)."""
    t = task(issue(category=StatusCategory.IN_PROGRESS), start=CAL.subtract(TODAY, days_ago), duration=duration)
    t.complete = complete
    return t


def test_behind_schedule_is_orange() -> None:
    """6 of 8 days elapsed (75% expected), ends within 5 working days: under 60% is behind."""
    assert status_of(started(10)) is BarStatus.BEHIND
    assert PALETTE[BarStatus.BEHIND] == "#FB8C00"
    assert behind(started(10), TODAY, CAL) == (10, 75)
    reasons = risk_reasons(started(10), TODAY, CAL)
    assert any(r.startswith("behind schedule: 10% complete, 75% expected") for r in reasons)
    assert status_of(started(60)) is BarStatus.IN_PROGRESS  # 15 points of tolerance


def test_not_behind_when_far_from_the_end_or_not_started() -> None:
    assert status_of(started(0, days_ago=6, duration=20)) is BarStatus.IN_PROGRESS  # 14 days left
    not_yet = task(issue(category=StatusCategory.IN_PROGRESS), start=date(2026, 10, 26), duration=3)
    assert behind(not_yet, TODAY, CAL) is None


def test_late_wins_over_behind() -> None:
    t = started(0)
    assert t.issue is not None
    t.issue.due_date = date(2026, 10, 22)  # ends on the 23rd: after the Jira due date
    assert status_of(t) is BarStatus.LATE


def test_test_aging_is_a_risk_reason() -> None:
    review = issue(category=StatusCategory.IN_PROGRESS, status="Under Review")
    review.phase = Phase.IN_REVIEW
    review.review_since = date(2026, 10, 12)  # 8 working days before TODAY
    in_test = task(review, duration=20)
    assert review_age(in_test, TODAY, CAL) == 8
    assert "in test for 8 working days, since 2026-10-12" in risk_reasons(in_test, TODAY, CAL)
    review.review_since = date(2026, 10, 19)
    assert not risk_reasons(task(review, duration=20), TODAY, CAL)


def test_a_test_planned_later_does_not_age() -> None:
    """In review since the 12th, but the test is planned on the 20th: 2 days of test, not 8 of review."""
    review = issue(category=StatusCategory.IN_PROGRESS, status="Under Review")
    review.phase, review.review_since = Phase.IN_REVIEW, date(2026, 10, 12)
    planned = task(review, duration=20)
    planned.review = ReviewPlan(date(2026, 10, 20), 3)
    assert review_age(planned, TODAY, CAL) == 2


@pytest.mark.parametrize(
    ("phase", "expected"),
    [
        (Phase.IN_PROGRESS, BarStatus.IN_PROGRESS),
        (Phase.IN_REVIEW, BarStatus.IN_REVIEW),
        (Phase.TO_DO, BarStatus.TO_DO),
        (Phase.SUSPENDED, BarStatus.TO_DO),
        (None, BarStatus.TO_DO),
    ],
)
def test_the_status_color_drops_the_alerts(phase: Phase | None, expected: BarStatus) -> None:
    for alert in (BarStatus.LATE, BarStatus.BLOCKED, BarStatus.BEHIND):
        assert status_color(PALETTE[alert], phase) == PALETTE[expected]  # red and orange: the bar and the Jira ID only


def test_the_status_color_keeps_the_other_colors() -> None:
    assert status_color(PALETTE[BarStatus.IN_REVIEW], Phase.IN_REVIEW) == PALETTE[BarStatus.IN_REVIEW]
    assert status_color("#123456", Phase.IN_PROGRESS) == "#123456"  # chosen by hand


@pytest.mark.parametrize(
    ("start", "duration", "complete", "expected"),
    [
        (date(2026, 10, 12), 3, 100, BarStatus.DONE),  # done wins, even if past
        (date(2026, 10, 19), 2, 50, BarStatus.LATE),  # last day Tuesday, before today
        (date(2026, 10, 26), 2, 0, BarStatus.TO_DO),
        (date(2026, 10, 21), 2, 0, BarStatus.BEHIND),  # ends today, half of its days gone, 0%
        (date(2026, 10, 21), 2, 50, BarStatus.IN_PROGRESS),
        (date(2026, 10, 22), 10, 0, BarStatus.IN_PROGRESS),
        (date(2026, 10, 21), 0, 0, BarStatus.LATE),  # a milestone already past
        (date(2026, 10, 23), 0, 0, BarStatus.TO_DO),
    ],
)
def test_progress_status_without_issue(start: date, duration: int, complete: int, expected: BarStatus) -> None:
    assert progress_status(start, duration, complete, TODAY, WorkCalendar()) is expected


@pytest.mark.parametrize(
    ("status", "phase", "start", "complete", "expected"),
    [
        ("Approved", Phase.READY, date(2026, 10, 12), 40, (BarStatus.DONE, BarStatus.DONE)),  # closed, even under 100%
        ("Under Review", Phase.IN_REVIEW, date(2026, 10, 21), 0, (BarStatus.IN_REVIEW, BarStatus.IN_REVIEW)),
        ("Under Review", Phase.IN_REVIEW, date(2026, 10, 12), 0, (BarStatus.LATE, BarStatus.IN_REVIEW)),  # past
        ("In corso", Phase.IN_PROGRESS, date(2026, 10, 21), 0, (BarStatus.BEHIND, BarStatus.IN_PROGRESS)),
        ("In corso", Phase.IN_PROGRESS, date(2026, 10, 21), 50, (BarStatus.IN_PROGRESS, BarStatus.IN_PROGRESS)),
        ("To Do", Phase.TO_DO, date(2026, 10, 21), 0, (BarStatus.TO_DO, BarStatus.TO_DO)),  # no behind before start
        ("Bloccato", None, date(2026, 10, 26), 0, (BarStatus.BLOCKED, BarStatus.TO_DO)),
        ("Cancelled", Phase.DISCARDED, date(2026, 10, 12), 0, (BarStatus.OUTSIDE_JIRA, BarStatus.OUTSIDE_JIRA)),
        ("", None, date(2026, 10, 12), 0, (BarStatus.LATE, BarStatus.IN_PROGRESS)),  # no status: dates and %
        ("Whatever", None, date(2026, 10, 26), 0, (BarStatus.TO_DO, BarStatus.TO_DO)),
    ],
)
def test_file_status_from_the_status_then_the_dates(
    status: str, phase: Phase | None, start: date, complete: int, expected: tuple[BarStatus, BarStatus]
) -> None:
    assert file_status(status, phase, start, 2, complete, TODAY, WorkCalendar()) == expected
