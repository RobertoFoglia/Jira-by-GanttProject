"""The test columns of a `.gan` task ("Test planned on", "Test days"): see `services/review.py`."""

from datetime import date

from jira_gantt.gan import columns
from jira_gantt.gan.reader import GanFile, GanTask
from jira_gantt.services.review import DEFAULT_TEST_DAYS, ReviewPlan, ReviewWindow, review_window
from jira_gantt.workdays import WorkCalendar


def review_plan(gan: GanFile, task: GanTask) -> ReviewPlan:
    """The test columns of a task; values that cannot be read count as empty."""
    planned, days = gan.value(task, columns.TEST_PLANNED_ON), gan.value(task, columns.TEST_DAYS)
    try:
        when = date.fromisoformat(planned) if planned else None
    except ValueError:
        when = None
    try:
        length = int(float(days)) if days else DEFAULT_TEST_DAYS
    except ValueError:
        length = DEFAULT_TEST_DAYS
    return ReviewPlan(when, length if length > 0 else DEFAULT_TEST_DAYS)


def review_plans(gan: GanFile) -> dict[str, ReviewPlan]:
    """Jira ID → test plan, for the tasks whose test columns are filled."""
    found = {}
    for key, task in gan.by_key().items():
        if gan.value(task, columns.TEST_PLANNED_ON) or gan.value(task, columns.TEST_DAYS):
            found[key] = review_plan(gan, task)
    return found


def task_window(gan: GanFile, task: GanTask, in_review: bool, calendar: WorkCalendar) -> ReviewWindow | None:
    """The window of a task whose issue is in review, from its columns; None otherwise."""
    since = gan.value(task, columns.UNDER_REVIEW_SINCE)
    if not in_review or not since:
        return None
    try:
        review_since = date.fromisoformat(since)
    except ValueError:
        return None
    window = review_window(review_since, review_plan(gan, task), calendar)
    return window if task.start < window.dev_end else None  # a task moved by hand after its review: no split
