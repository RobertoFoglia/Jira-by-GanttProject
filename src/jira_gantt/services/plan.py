"""From Jira issues to the Gantt plan: hierarchy, durations and dates.

Rules (see CLAUDE.md, "Decisions"):
- hierarchy: epic → story/task → sub-task; when there are epics, issues without an epic go into the "No epic" group;
- duration of open leaves: remaining estimate, then original; without an estimate 1 provisional day, "to estimate";
- closed leaves: end at the first transition to a "ready" status (e.g. Approved), then "released", then the resolution
  date (Jira rewrites it on release); start at the first transition to "In Progress", otherwise the duration comes
  from the logged time, then the original estimate, then 1;
- in-progress leaves: start at the first transition to "In Progress" and end at the start date plus the remaining
  estimate;
- to-do leaves (and in-progress ones without history): start on the start date or after their predecessors
  ("blocks" links, finish-to-start);
- completion: 100 for closed issues, otherwise spent / (spent + remaining) from Jira time tracking; summaries average
  their children weighted by duration;
- suspensions (periods in a suspended status): the leaf becomes a summary of its working segments "part 1",
  "part 2"…, linked finish-to-start with a lag equal to the pause, so the pause stays empty in the Gantt;
- summary tasks span their children.
"""

import math
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import date
from graphlib import CycleError, TopologicalSorter
from itertools import pairwise
from typing import ClassVar

from jira_gantt.models.jira import STARTED_PHASES, IssueKind, JiraIssue, Phase
from jira_gantt.services.review import ReviewPlan, review_window
from jira_gantt.workdays import WorkCalendar

NO_EPIC_GROUP = "No epic"


class EstimateSource:
    JIRA = "jira"
    TO_ESTIMATE = "to estimate"
    SUMMARY = "summary"
    # values written before the English translation, to recognise when reading older .gan files
    OLD_NAMES: ClassVar[dict[str, str]] = {"da stimare": TO_ESTIMATE, "riassunto": SUMMARY}


@dataclass
class PlanTask:
    name: str
    issue: JiraIssue | None = None
    children: list["PlanTask"] = field(default_factory=list)
    start: date | None = None
    duration: int = 0
    estimate_source: str = ""
    jira_estimate_days: int | None = None
    complete: int = 0
    owner: JiraIssue | None = None  # for a segment: the issue it is a part of
    next_segment: "PlanTask | None" = None
    lag: int = 0  # working days of pause before the next segment
    review: ReviewPlan = field(default_factory=ReviewPlan)  # the test, while the issue is in review

    @property
    def segment_of(self) -> str | None:
        return self.owner.key if self.owner else None

    @property
    def has_segments(self) -> bool:
        return bool(self.children) and all(child.owner is not None for child in self.children)

    @property
    def key(self) -> str | None:
        return self.issue.key if self.issue else None

    @property
    def is_summary(self) -> bool:
        return bool(self.children)

    def walk(self) -> Iterator["PlanTask"]:
        yield self
        for child in self.children:
            yield from child.walk()

    def leaves(self) -> Iterator["PlanTask"]:
        if not self.children:
            yield self
        for child in self.children:
            yield from child.leaves()


@dataclass(frozen=True)
class Link:
    """Finish-to-start dependency: `before` blocks `after`."""

    before: str
    after: str


@dataclass
class PlanReport:
    links: list[Link] = field(default_factory=list)
    dropped_links: list[Link] = field(default_factory=list)
    external_links: list[tuple[str, str]] = field(default_factory=list)
    to_estimate: list[str] = field(default_factory=list)


@dataclass
class Plan:
    roots: list[PlanTask]
    report: PlanReport

    def walk(self) -> Iterator[PlanTask]:
        for root in self.roots:
            yield from root.walk()

    def by_key(self) -> dict[str, PlanTask]:
        return {task.key: task for task in self.walk() if task.key}


def build_plan(
    issues: dict[str, JiraIssue],
    start_date: date,
    calendar: WorkCalendar,
    hours_per_day: int,
    reviews: dict[str, ReviewPlan] | None = None,
) -> Plan:
    """`reviews`: the test columns of the previous `.gan` by Jira ID (issues in review end with their test)."""
    roots = build_tree(issues)
    plan = Plan(roots, PlanReport())
    _collect_links(plan, issues)
    _schedule(plan, start_date, calendar, hours_per_day, reviews or {})
    return plan


def build_tree(issues: dict[str, JiraIssue]) -> list[PlanTask]:
    nodes = {key: PlanTask(name=issue.summary, issue=issue) for key, issue in issues.items()}
    roots: list[PlanTask] = []
    for key, issue in issues.items():
        parent = _parent_key(issue, issues)
        if parent:
            nodes[parent].children.append(nodes[key])
        else:
            roots.append(nodes[key])
    epics = [r for r in roots if r.issue and r.issue.kind is IssueKind.EPIC]
    orphans = [r for r in roots if not (r.issue and r.issue.kind is IssueKind.EPIC)]
    if epics and orphans:
        return [*epics, PlanTask(name=NO_EPIC_GROUP, children=orphans)]
    return roots


def _parent_key(issue: JiraIssue, issues: dict[str, JiraIssue]) -> str | None:
    if issue.kind is IssueKind.EPIC:
        return None
    if issue.kind is IssueKind.SUBTASK and issue.parent_key in issues:
        return issue.parent_key
    if issue.epic_key in issues:
        return issue.epic_key
    return None


def _collect_links(plan: Plan, issues: dict[str, JiraIssue]) -> None:
    seen: set[Link] = set()
    for issue in issues.values():
        pairs = [(issue.key, other) for other in issue.blocks] + [(other, issue.key) for other in issue.blocked_by]
        for before, after in pairs:
            if before in issues and after in issues and before != after:
                link = Link(before, after)
                if link not in seen:
                    seen.add(link)
                    plan.report.links.append(link)
            elif before not in issues:
                plan.report.external_links.append((before, after))


def _leaf_duration(issue: JiraIssue, hours_per_day: int) -> tuple[int, str, int | None]:
    """(days, source, Jira estimate in days)."""
    if issue.is_done:
        seconds = issue.time_spent_s or issue.original_estimate_s
    else:
        seconds = issue.remaining_estimate_s or issue.original_estimate_s
    if seconds:
        days = max(1, math.ceil(seconds / (hours_per_day * 3600)))
        return days, EstimateSource.JIRA, days
    if issue.is_done:
        return 1, EstimateSource.JIRA, None
    return 1, EstimateSource.TO_ESTIMATE, None


def completion(issue: JiraIssue) -> int:
    """Percent complete: 100 when the work is over, otherwise logged time over logged plus remaining time."""
    if issue.is_done:
        return 100
    spent, remaining = issue.time_spent_s or 0, issue.remaining_estimate_s or 0
    if spent <= 0 or spent + remaining <= 0:
        return 0
    return min(99, round(100 * spent / (spent + remaining)))


def _schedule(
    plan: Plan, start_date: date, calendar: WorkCalendar, hours_per_day: int, reviews: dict[str, ReviewPlan]
) -> None:
    by_key = plan.by_key()
    leaves = [leaf for root in plan.roots for leaf in root.leaves()]
    for leaf in leaves:
        if leaf.issue is None:  # empty group: does not happen, but stays valid
            leaf.duration, leaf.estimate_source = 1, EstimateSource.TO_ESTIMATE
            continue
        leaf.duration, leaf.estimate_source, leaf.jira_estimate_days = _leaf_duration(leaf.issue, hours_per_day)
        leaf.complete = completion(leaf.issue)
        if leaf.estimate_source == EstimateSource.TO_ESTIMATE:
            plan.report.to_estimate.append(leaf.issue.key)

    origin_start = calendar.next_workday(start_date)
    for leaf in leaves:
        if leaf.issue is not None:
            _place_started(leaf, leaf.issue, origin_start, calendar, reviews.get(leaf.issue.key, ReviewPlan()))

    predecessors = _leaf_predecessors(plan, by_key)
    ends: dict[int, date] = {id(leaf): calendar.add(leaf.start, leaf.duration) for leaf in leaves if leaf.start}
    for leaf in _topological(leaves, predecessors, plan):
        if leaf.start is not None:
            continue
        earliest = max([origin_start, *(ends[id(p)] for p in predecessors.get(id(leaf), []))])
        leaf.start = calendar.next_workday(earliest)
        ends[id(leaf)] = calendar.add(leaf.start, leaf.duration)

    for leaf in leaves:
        if leaf.issue is not None and leaf.issue.suspensions and leaf.start is not None:
            _split_suspended(leaf, leaf.issue, origin_start, calendar)

    for root in plan.roots:
        _summarize(root, calendar)


def _split_suspended(leaf: PlanTask, issue: JiraIssue, origin_start: date, calendar: WorkCalendar) -> None:
    """Working segments of a leaf: its span minus the suspensions (an open one lasts until the start date)."""
    assert leaf.start is not None  # noqa: S101 - checked by the caller
    end = calendar.add(leaf.start, leaf.duration)
    intervals: list[tuple[date, date]] = []
    cursor = leaf.start
    for pause in sorted(issue.suspensions, key=lambda s: s.start):
        pause_end = pause.end or max(origin_start, pause.start)
        if pause.start >= end:
            break
        if pause.start > cursor and calendar.count(cursor, pause.start) > 0:
            intervals.append((cursor, pause.start))
        cursor = max(cursor, pause_end)
    if cursor < end and calendar.count(cursor, end) > 0:
        intervals.append((cursor, end))
    if len(intervals) < 2:
        return
    segments = []
    for number, (start, stop) in enumerate(intervals, 1):
        first_day = calendar.next_workday(start)
        segments.append(
            PlanTask(
                name=f"{issue.key} part {number}",
                owner=issue,
                start=first_day,
                duration=calendar.count(first_day, stop),
                complete=leaf.complete,
                estimate_source=leaf.estimate_source,
            )
        )
    for before, after in pairwise(segments):
        assert before.start is not None and after.start is not None  # noqa: S101 - set just above
        before.next_segment = after
        before.lag = calendar.count(calendar.add(before.start, before.duration), after.start)
    leaf.children = segments


def _place_started(
    leaf: PlanTask, issue: JiraIssue, origin_start: date, calendar: WorkCalendar, review: ReviewPlan
) -> None:
    """Leaves already started or closed stay where Jira puts them: dependencies do not move them.

    - closed: ends on the day it became ready (or released, or resolved); starts at the transition to "In Progress"
      if known, otherwise the duration comes from the logged time;
    - in progress, with a known transition to "In Progress": starts that day and lasts until the start date plus the
      remaining estimate;
    - in review: starts that day and ends with its test (`services/review.py`): development until the review, then
      the test on its planned date ("Test planned on") for its "Test days".
    To-do leaves stay without a date: the topological order places them.
    """
    started = calendar.next_workday(issue.started_at) if issue.started_at else None
    if issue.is_done:
        resolved = issue.ready_at or issue.released_at or issue.resolution_date or origin_start
        last_day = resolved if calendar.is_workday(resolved) else calendar.previous_workday(resolved)
        end = calendar.add(last_day, 1)
        if started is not None and started < end:
            leaf.start, leaf.duration = started, calendar.count(started, end)
        else:
            leaf.start = calendar.subtract(end, leaf.duration)
    elif started is not None and issue.current_phase is Phase.IN_REVIEW and issue.review_since is not None:
        leaf.review = review
        window = review_window(issue.review_since, review, calendar)
        if started < window.dev_end:
            leaf.start, leaf.duration = started, calendar.count(started, window.test_end)
        else:  # in review on the day it started
            leaf.start, leaf.duration = window.test_start, calendar.count(window.test_start, window.test_end)
    elif started is not None and issue.current_phase in STARTED_PHASES | {Phase.SUSPENDED}:
        leaf.start = started
        leaf.duration += calendar.count(started, max(origin_start, started))


def _leaf_predecessors(plan: Plan, by_key: dict[str, PlanTask]) -> dict[int, list[PlanTask]]:
    """Dependencies between issues, expanded to leaves: if A blocks B, every leaf of A precedes every leaf of B."""
    predecessors: dict[int, list[PlanTask]] = {}
    for link in plan.report.links:
        before_leaves = list(by_key[link.before].leaves())
        after_leaves = list(by_key[link.after].leaves())
        for after in after_leaves:
            for before in before_leaves:
                if before is not after:
                    predecessors.setdefault(id(after), []).append(before)
    return predecessors


def _topological(leaves: list[PlanTask], predecessors: dict[int, list[PlanTask]], plan: Plan) -> list[PlanTask]:
    """Topological order of the leaves. A cycle is broken by dropping a link, which goes into the report."""
    by_id = {id(leaf): leaf for leaf in leaves}
    while True:
        graph = {id(leaf): {id(p) for p in predecessors.get(id(leaf), [])} for leaf in leaves}
        try:
            return [by_id[node] for node in TopologicalSorter(graph).static_order()]
        except CycleError as error:
            cycle: list[int] = error.args[1]
            _drop_link_between(by_id[cycle[0]], by_id[cycle[1]], plan, predecessors)


def _drop_link_between(first: PlanTask, second: PlanTask, plan: Plan, predecessors: dict[int, list[PlanTask]]) -> None:
    """Drops the link producing the edge `first` → `second` (first precedes second in the cycle)."""
    by_key = plan.by_key()
    for link in plan.report.links:
        before = {id(leaf) for leaf in by_key[link.before].leaves()}
        after = {id(leaf) for leaf in by_key[link.after].leaves()}
        if id(first) in before and id(second) in after:
            plan.report.links.remove(link)
            plan.report.dropped_links.append(link)
            predecessors.clear()
            predecessors.update(_leaf_predecessors(plan, by_key))
            return
    raise RuntimeError("dependency cycle without a link to drop")  # pragma: no cover


def _summarize(task: PlanTask, calendar: WorkCalendar) -> None:
    if not task.children:
        return
    for child in task.children:
        _summarize(child, calendar)
    starts = [c.start for c in task.children if c.start]
    ends = [calendar.add(c.start, c.duration) for c in task.children if c.start]
    task.start = min(starts)
    task.duration = calendar.count(task.start, max(ends))
    if task.has_segments:
        return  # an issue split by suspensions keeps its own estimate source and completion
    task.estimate_source = EstimateSource.SUMMARY
    weight = sum(max(c.duration, 1) for c in task.children)
    task.complete = round(sum(c.complete * max(c.duration, 1) for c in task.children) / weight)
