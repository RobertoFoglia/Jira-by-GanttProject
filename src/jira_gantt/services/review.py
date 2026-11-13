"""The testing phase of an issue in review, on its own bar.

On Jira testing has no sub-task: it is the "in review" phase. The task of an issue in review spans development, the
wait for the test and the test, and the `.gan` says when the test is planned:
- "Test planned on" (date, set by hand): the test starts that day; before it the test waits ("suspended"), and the
  viewer draws the wait as a dashed line, not as a bar. Empty: the test starts when the issue entered review;
- "Test days" (set by hand, default 1): how long the test lasts.

Development ends when the issue entered review ("Under review since"). The end of the task is the end of the test:
past it, and not approved, the issue is late as any other. The push counts only development and test as work, never
the wait. Reading the columns from a `.gan`: `gan/review.py`.
"""

from dataclasses import dataclass
from datetime import date

from jira_gantt.workdays import WorkCalendar

DEFAULT_TEST_DAYS = 1


@dataclass(frozen=True)
class ReviewPlan:
    """What the `.gan` says about the test of an issue: planned start (None: at once) and working days."""

    planned: date | None = None
    days: int = DEFAULT_TEST_DAYS


@dataclass(frozen=True)
class ReviewWindow:
    dev_end: date  # exclusive: the day the issue entered review
    test_start: date
    test_end: date  # exclusive, as GanttProject ends: the end of the task

    @property
    def waiting(self) -> bool:
        return self.test_start > self.dev_end


def review_window(review_since: date, plan: ReviewPlan, calendar: WorkCalendar) -> ReviewWindow:
    dev_end = calendar.next_workday(review_since)
    start = max(dev_end, calendar.next_workday(plan.planned)) if plan.planned else dev_end
    return ReviewWindow(dev_end, start, calendar.add(start, max(plan.days, 1)))
