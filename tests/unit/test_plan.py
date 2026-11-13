from datetime import date

import pytest

from jira_gantt.services.plan import NO_EPIC_GROUP, EstimateSource, Link, build_plan
from jira_gantt.services.review import ReviewPlan
from jira_gantt.workdays import WorkCalendar
from tests.conftest import FakeJira, raw_issue
from tests.conftest import mapped_issues as issues_of

START = date(2026, 10, 22)  # Thursday


@pytest.fixture
def cal() -> WorkCalendar:
    return WorkCalendar()


def test_example_stream_schedule(stream_example: FakeJira, cal: WorkCalendar) -> None:
    plan = build_plan(issues_of(stream_example), START, cal, hours_per_day=8)
    tasks = plan.by_key()

    assert [r.key for r in plan.roots] == ["FD-1"]
    assert [c.key for c in tasks["FD-1"].children] == ["FD-2", "FD-3", "FD-4"]
    # in progress since 15/10: 5 days already elapsed until the start date (22/10) + 2 of remaining estimate
    assert (tasks["FD-21"].start, tasks["FD-21"].duration) == (date(2026, 10, 15), 7)
    # closed: from the transition to "In Progress" (19/10) to the resolution (20/10)
    assert (tasks["FD-22"].start, tasks["FD-22"].duration) == (date(2026, 10, 19), 2)
    # FD-2 blocks FD-3: FD-3 starts after the last leaf of FD-2 (exclusive end Monday 26)
    assert (tasks["FD-3"].start, tasks["FD-3"].duration) == (date(2026, 10, 26), 3)
    # no estimate: 1 provisional day, to estimate
    assert (tasks["FD-4"].start, tasks["FD-4"].duration) == (START, 1)
    assert tasks["FD-4"].estimate_source == EstimateSource.TO_ESTIMATE
    assert plan.report.to_estimate == ["FD-4"]
    # summaries: they span their children
    assert (tasks["FD-2"].start, tasks["FD-2"].duration) == (date(2026, 10, 15), 7)
    assert (tasks["FD-1"].start, tasks["FD-1"].duration) == (date(2026, 10, 15), 10)
    assert plan.report.links == [Link("FD-2", "FD-3")]


def test_in_progress_without_history_is_scheduled_like_todo(fake_jira: FakeJira, cal: WorkCalendar) -> None:
    fake_jira.add(raw_issue("T-1", "Task", category="indeterminate", remaining_h=16))
    task = build_plan(issues_of(fake_jira), START, cal, hours_per_day=8).by_key()["T-1"]
    assert (task.start, task.duration) == (START, 2)


def test_done_without_history_uses_logged_time(fake_jira: FakeJira, cal: WorkCalendar) -> None:
    fake_jira.add(raw_issue("T-1", "Task", category="done", spent_h=24, resolved="2026-10-21"))
    task = build_plan(issues_of(fake_jira), START, cal, hours_per_day=8).by_key()["T-1"]
    assert (task.start, task.duration) == (date(2026, 10, 19), 3)  # Mon-Wed, resolved Wednesday 21


def test_in_progress_task_is_not_moved_by_dependencies(fake_jira: FakeJira, cal: WorkCalendar) -> None:
    fake_jira.add(
        raw_issue("T-1", "Task", remaining_h=40, blocks=["T-2"]),
        raw_issue("T-2", "Task", category="indeterminate", started="2026-10-20", remaining_h=8),
    )
    tasks = build_plan(issues_of(fake_jira), START, cal, hours_per_day=8).by_key()
    assert tasks["T-2"].start == date(2026, 10, 20)  # already started: the fact wins over the dependency
    assert tasks["T-1"].start == START


def test_cycle_is_broken_and_reported(fake_jira: FakeJira, cal: WorkCalendar) -> None:
    fake_jira.add(
        raw_issue("C-1", "Task", remaining_h=8, blocks=["C-2"]),
        raw_issue("C-2", "Task", remaining_h=8, blocks=["C-1"]),
    )
    plan = build_plan(issues_of(fake_jira), START, cal, hours_per_day=8)
    assert len(plan.report.dropped_links) == 1
    assert len(plan.report.links) == 1
    tasks = plan.by_key()
    first, second = sorted([tasks["C-1"], tasks["C-2"]], key=lambda t: t.start or START)
    assert second.start == cal.add(first.start or START, 1)


def test_issues_without_epic_are_grouped_when_epics_exist(fake_jira: FakeJira, cal: WorkCalendar) -> None:
    fake_jira.add(raw_issue("E-1", "Epic"), raw_issue("E-2", "Story", epic="E-1"), raw_issue("T-1", "Task"))
    plan = build_plan(issues_of(fake_jira), START, cal, hours_per_day=8)
    assert [r.name for r in plan.roots] == ["Summary E-1", NO_EPIC_GROUP]
    assert plan.roots[1].children[0].key == "T-1"


def test_link_to_issue_outside_stream_is_external(fake_jira: FakeJira, cal: WorkCalendar) -> None:
    issue = raw_issue("T-1", "Task")
    issue["fields"]["issuelinks"] = [{"type": {"name": "Blocks"}, "inwardIssue": {"key": "OTHER-7"}}]
    fake_jira.add(issue)
    plan = build_plan(issues_of(fake_jira), START, cal, hours_per_day=8)
    assert plan.report.external_links == [("OTHER-7", "T-1")]
    assert plan.report.links == []


def test_ready_issue_ends_when_approved_not_when_released(fake_jira: FakeJira, cal: WorkCalendar) -> None:
    fake_jira.add(
        raw_issue(
            "T-1",
            "Task",
            status="Released",
            spent_h=40,
            resolved="2026-10-13",  # Jira rewrites the resolution date on release
            history=[("2026-10-01", "In Progress"), ("2026-10-07", "Approved"), ("2026-10-13", "Released")],
        )
    )
    task = build_plan(issues_of(fake_jira), START, cal, hours_per_day=8).by_key()["T-1"]
    assert (task.start, cal.add(task.start or START, task.duration)) == (date(2026, 10, 1), date(2026, 10, 8))
    assert task.complete == 100


def test_completion_from_time_tracking(fake_jira: FakeJira, cal: WorkCalendar) -> None:
    fake_jira.add(
        raw_issue("E-1", "Epic"),
        raw_issue("S-1", "Story", epic="E-1", category="indeterminate", spent_h=24, remaining_h=8),
        raw_issue("S-2", "Story", epic="E-1", remaining_h=8),
    )
    tasks = build_plan(issues_of(fake_jira), START, cal, hours_per_day=8).by_key()
    assert (tasks["S-1"].complete, tasks["S-2"].complete) == (75, 0)
    assert tasks["E-1"].complete == 38  # weighted by duration: (75 x 1 + 0 x 1) / 2


def test_working_status_is_in_progress_despite_its_done_category(fake_jira: FakeJira, cal: WorkCalendar) -> None:
    fake_jira.add(raw_issue("T-1", "Task", status="Working", remaining_h=8, history=[("2026-10-19", "Working")]))
    task = build_plan(issues_of(fake_jira), START, cal, hours_per_day=8).by_key()["T-1"]
    assert task.complete == 0
    assert task.start == date(2026, 10, 19)


def test_suspension_splits_the_leaf_into_segments(fake_jira: FakeJira, cal: WorkCalendar) -> None:
    fake_jira.add(
        raw_issue(
            "T-1",
            "Task",
            status="In Progress",
            remaining_h=16,
            history=[("2026-10-05", "In Progress"), ("2026-10-08", "Suspended"), ("2026-10-15", "In Progress")],
        )
    )
    task = build_plan(issues_of(fake_jira), START, cal, hours_per_day=8).by_key()["T-1"]
    assert task.has_segments
    parts = [(s.name, s.start, s.duration, s.segment_of) for s in task.children]
    assert parts == [
        ("T-1 part 1", date(2026, 10, 5), 3, "T-1"),  # Mon 5 - Wed 7
        ("T-1 part 2", date(2026, 10, 15), 7, "T-1"),  # Thu 15 - Fri 23: 6 days to the start date + 2 remaining - 1
    ]
    assert task.children[0].lag == 5  # Thu 8 - Wed 14
    assert (task.start, task.duration) == (date(2026, 10, 5), 15)  # the issue spans its parts and the pause
    assert task.estimate_source == "jira"


def test_open_suspension_resumes_on_the_start_date(fake_jira: FakeJira, cal: WorkCalendar) -> None:
    fake_jira.add(
        raw_issue(
            "T-1",
            "Task",
            status="Suspended",
            remaining_h=8,
            history=[("2026-10-12", "In Progress"), ("2026-10-15", "Suspended")],
        )
    )
    task = build_plan(issues_of(fake_jira), START, cal, hours_per_day=8).by_key()["T-1"]
    assert [(s.start, s.duration) for s in task.children] == [(date(2026, 10, 12), 3), (START, 1)]


def test_an_issue_in_review_ends_with_its_test(fake_jira: FakeJira, cal: WorkCalendar) -> None:
    """Developed Mon 5 - Fri 9, in review since Mon 12: without a planned date the test is Mon 12, 1 day."""
    fake_jira.add(
        raw_issue(
            "T-1",
            "Task",
            status="Under Review",
            remaining_h=40,
            history=[("2026-10-05", "In Progress"), ("2026-10-12", "Under Review")],
        )
    )
    issues = issues_of(fake_jira)
    task = build_plan(issues, START, cal, hours_per_day=8).by_key()["T-1"]
    assert (task.start, cal.add(task.start or START, task.duration)) == (date(2026, 10, 5), date(2026, 10, 13))
    # the test planned in the .gan for Mon 2 November, 2 days: the bar ends with it, the wait in between
    planned = build_plan(issues, START, cal, 8, {"T-1": ReviewPlan(date(2026, 11, 2), 2)}).by_key()["T-1"]
    assert (planned.start, cal.add(planned.start or START, planned.duration)) == (date(2026, 10, 5), date(2026, 11, 4))
    assert planned.review == ReviewPlan(date(2026, 11, 2), 2)
