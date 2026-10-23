from datetime import date

import pytest

from jira_gantt.gan.colors import PALETTE, BarStatus, bar_status, risk_note, risk_reasons
from jira_gantt.models.jira import IssueKind, JiraIssue, StatusCategory
from jira_gantt.services.plan import EstimateSource, PlanTask
from jira_gantt.workdays import WorkCalendar

TODAY = date(2026, 10, 22)  # giovedì
CAL = WorkCalendar()
STATUS_NAMES = {
    StatusCategory.NEW: "Da fare",
    StatusCategory.IN_PROGRESS: "In corso",
    StatusCategory.DONE: "Completato",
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
        summary=f"Titolo {key}",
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


def test_blocked_status_name_wins_over_to_estimate() -> None:
    blocked = task(issue(category=StatusCategory.IN_PROGRESS, status="Bloccato"), source=EstimateSource.TO_ESTIMATE)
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
    assert status_of(task(issue(category=StatusCategory.IN_PROGRESS, blocked_by=["ALTRO-1"]))) is BarStatus.IN_PROGRESS


def test_to_do_issue_waiting_for_predecessor_is_not_blocked() -> None:
    blocker = issue("FD-9", StatusCategory.IN_PROGRESS)
    assert status_of(task(issue(blocked_by=["FD-9"])), blocker) is BarStatus.TO_DO


def test_late_when_last_day_after_jira_due_date() -> None:
    # parte giovedì 22, dura 2 giorni: ultimo giorno venerdì 23
    assert status_of(task(issue(due=date(2026, 10, 22)))) is BarStatus.LATE
    assert status_of(task(issue(due=date(2026, 10, 23)))) is not BarStatus.LATE  # finisce il giorno della scadenza


def test_late_when_last_day_already_passed() -> None:
    assert status_of(task(issue(category=StatusCategory.IN_PROGRESS), start=date(2026, 10, 19))) is BarStatus.LATE


def test_at_risk_keeps_the_status_color() -> None:
    to_estimate = task(issue(category=StatusCategory.IN_PROGRESS), source=EstimateSource.TO_ESTIMATE)
    assert status_of(to_estimate) is BarStatus.IN_PROGRESS
    assert status_of(task(issue(due=date(2026, 10, 28)), duration=1)) is BarStatus.TO_DO


def test_risk_reason_to_estimate() -> None:
    reasons = risk_reasons(task(issue(), source=EstimateSource.TO_ESTIMATE), TODAY, CAL)
    assert len(reasons) == 1
    assert reasons[0].startswith("da stimare")


def test_risk_reason_due_within_five_workdays() -> None:
    soon = task(issue(due=date(2026, 10, 28)), duration=1)  # gio 22 … mer 28 = 5 giorni lavorativi
    later = task(issue(due=date(2026, 10, 29)), duration=1)  # 6 giorni lavorativi
    assert risk_reasons(soon, TODAY, CAL) == [
        "scadenza Jira vicina: 2026-10-28 (fra 5 giorni lavorativi, oggi compreso)"
    ]
    assert risk_reasons(later, TODAY, CAL) == []
    assert risk_reasons(task(issue(due=TODAY), duration=1), TODAY, CAL) == ["scadenza Jira vicina: 2026-10-22 (oggi)"]


def test_no_risk_for_done_issues_and_groups() -> None:
    done = task(issue(category=StatusCategory.DONE, due=TODAY), source=EstimateSource.TO_ESTIMATE)
    assert risk_reasons(done, TODAY, CAL) == []
    assert risk_reasons(task(None), TODAY, CAL) == []


def test_risk_note_lists_every_reason() -> None:
    note = risk_note(["primo", "secondo"], TODAY)
    assert note == "A rischio (calcolato il 2026-10-22):\n- primo\n- secondo"


def test_group_and_gone_issue_are_outside_jira() -> None:
    assert status_of(task(None)) is BarStatus.OUTSIDE_JIRA
    gone = issue(category=StatusCategory.IN_PROGRESS, status="non più in Jira (2026-10-22)")
    assert status_of(task(gone)) is BarStatus.OUTSIDE_JIRA


def test_blocked_and_late_share_red_and_there_is_no_amber() -> None:
    assert PALETTE[BarStatus.BLOCKED] == PALETTE[BarStatus.LATE] == "#E53935"
    assert "#FB8C00" not in PALETTE.values()
