"""Pull: a new version of the stream's `.gan` with the updates from Jira, without losing what was planned by hand.

1. If the latest `.gan` has planning changes not written to Jira yet, the pull stops (push them first) unless a
   merge is requested: then the `.gan` keeps them.
2. The new version starts from a copy of the latest one and, if some date moved, gets a "Before pull YYYY-MM-DD
   HH:MM" baseline with its dates; the first pull of an ISO week whose dates differ from the latest weekly baseline
   also adds a "Week YYYY-Www" baseline with the updated dates. A pull that moves nothing adds no baseline.
3. Tasks and issues are matched only by "Jira ID"; names, labels and informational columns follow Jira.
4. Dates follow Jira only for the facts: issues started, ready, released or discarded. To-do issues keep the dates of
   the `.gan`, and Jira divergences go into the report.
5. The tree follows Jira: an issue moved on Jira to another epic or story moves there in the Gantt, keeping its id,
   dates, notes, dependencies and allocations. An issue moved by hand in the Gantt (its parent differs from the one
   the application wrote, `.plan.json`) stays where it is: the push writes it to Jira.
6. New issues of the perimeter are added under their story or epic; issues gone from it are deleted from the new
   version, with everything below them (the older versions keep them).
7. Every issue of the previous version must come back from Jira or have a reason (moved, out of the perimeter,
   deleted): one still under an issue whose children were read, but not returned, means an incomplete read, and the
   pull stops without writing anything.
"""

import re
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

from lxml import etree

from jira_gantt.clock import ROME
from jira_gantt.config import Settings
from jira_gantt.gan import GanValidationError, columns, notes, validate
from jira_gantt.gan.assignment import assignee_of, ensure_resource, set_assignee
from jira_gantt.gan.builder import RESOURCES_FIELD, GanDocument, add_view_column, remove_baseline, week_baseline
from jira_gantt.gan.colors import (
    APPLICATION_COLORS,
    FLAG_NOTE_TITLE,
    NO_LONGER_IN_JIRA,
    PALETTE,
    REMOVED_FROM_PERIMETER,
    BarStatus,
    bar_status,
    risk_reasons,
)
from jira_gantt.gan.reader import GanFile, GanTask, parse_tree, read_gan
from jira_gantt.gan.render import TaskRenderer, add_dependency, set_custom, set_notes
from jira_gantt.gan.review import review_plan, review_plans
from jira_gantt.jira.client import JiraClient
from jira_gantt.models.jira import STARTED_PHASES, IssueKind, JiraIssue
from jira_gantt.models.snapshot import JiraSnapshot
from jira_gantt.models.stream import StreamDefinition
from jira_gantt.models.version import Origin
from jira_gantt.services.fetch import FetchResult, fetch_stream_issues, lookup_issues
from jira_gantt.services.plan import NO_EPIC_GROUP, Plan, PlanTask, build_plan
from jira_gantt.services.report import render_template
from jira_gantt.services.streams import StreamError, StreamStore, VersionFiles, write_new
from jira_gantt.services.versions import PlanningChange, planning_base, planning_changes, planning_state, record_for
from jira_gantt.workdays import WorkCalendar

BEFORE_PULL = "Before pull {day} {time}"
_UNTIMED_BEFORE_PULL = re.compile(r"^Before pull (?P<day>\d{4}-\d{2}-\d{2})(?: \((?P<n>\d+)\))?$")
_VERSION_LINE = re.compile(r"^Version: .*$", re.MULTILINE)


class IncompleteReadError(StreamError):
    def __init__(self, missing: list[str]) -> None:
        self.missing = missing
        super().__init__(
            "Jira did not return issues of the previous version that are still under an issue of the stream: "
            f"{', '.join(missing)}. The read may be incomplete (network, permissions): nothing written, try again"
        )


@dataclass
class Outside:
    """The issues of the previous version or of the `.gan` that the fetch did not return."""

    rekeyed: dict[str, str] = field(default_factory=dict)  # old key → new key (moved to another project)
    reasons: dict[str, str] = field(default_factory=dict)  # key → why it left the stream


class UnexportedChangesError(StreamError):
    def __init__(self, changes: list[PlanningChange]) -> None:
        self.changes = changes
        listed = "; ".join(change.describe() for change in changes[:10])
        more = f" (and {len(changes) - 10} more)" if len(changes) > 10 else ""
        super().__init__(
            f"the latest .gan has planning changes not written to Jira: {listed}{more}. "
            "Run `jira-by-ganttproject push` first, or `jira-by-ganttproject pull --merge` to keep them in the new "
            "version"
        )


@dataclass
class PullSummary:
    stream_name: str
    slug: str
    version: str
    previous: str
    day: date
    perimeter: str
    baseline: str
    week_baseline: str = ""
    total: int = 0
    added: list[tuple[str, str]] = field(default_factory=list)
    renamed: list[tuple[str, str, str]] = field(default_factory=list)
    moved: list[tuple[str, str, str]] = field(default_factory=list)  # key, before, after
    status_changes: list[tuple[str, str, str]] = field(default_factory=list)
    assignee_changes: list[tuple[str, str, str]] = field(default_factory=list)
    resources_added: list[str] = field(default_factory=list)
    removed: list[tuple[str, str, str]] = field(default_factory=list)  # key, name, reason
    restructured: list[tuple[str, str, str]] = field(default_factory=list)  # key, parent before, parent now
    kept_moves: list[tuple[str, str, str, bool]] = field(default_factory=list)  # key, Gantt, Jira, moved on Jira too
    rekeyed: list[tuple[str, str]] = field(default_factory=list)
    divergences: list[tuple[str, str]] = field(default_factory=list)
    kept_changes: list[str] = field(default_factory=list)
    flags_added: list[tuple[str, str]] = field(default_factory=list)
    flags_removed: list[str] = field(default_factory=list)
    red: list[tuple[str, str, str]] = field(default_factory=list)
    at_risk: list[tuple[str, str, list[str]]] = field(default_factory=list)
    flagged: list[tuple[str, str, str]] = field(default_factory=list)  # key, summary, flag note line
    warnings: list[str] = field(default_factory=list)
    columns_added: list[str] = field(default_factory=list)  # names of the columns added to the task table


@dataclass(frozen=True)
class PullResult:
    definition: StreamDefinition
    gan: VersionFiles
    summary: PullSummary
    latest: Path
    latest_report: Path
    latest_warning: str | None = None


def pull_stream(slug: str, *, client: JiraClient, settings: Settings, now: datetime, merge: bool = False) -> PullResult:
    store = StreamStore(settings.streams_dir)
    definition = store.load(slug)
    latest = store.latest(slug)
    gan = read_gan(latest.gan)
    unexported = planning_changes(planning_state(gan), planning_base(store, slug, latest, gan))
    if unexported and not merge:
        raise UnexportedChangesError(unexported)

    today = now.date()
    fetched = fetch_stream_issues(client, definition.perimeter, definition.workflow)
    outside = _outside(client, fetched, definition, [*_snapshot_keys(latest), *gan.by_key()])
    calendar = WorkCalendar()
    start = max(definition.start_date or today, today)
    plan = build_plan(fetched.issues, start, calendar, settings.hours_per_day, review_plans(gan))
    version = store.next_version(slug, today)

    summary = PullSummary(
        stream_name=definition.name,
        slug=slug,
        version=version.label,
        previous=latest.label,
        day=today,
        perimeter=definition.perimeter.describe(),
        baseline="",
        kept_changes=[change.describe() for change in unexported],
        warnings=list(fetched.warnings),
    )
    previous = latest.read_record()
    updated = _Updater(gan.copy(), definition, fetched, plan, calendar, today, settings.jira_base_url, summary)
    updated.apply(
        outside,
        {(c.key, c.field) for c in unexported},
        previous.parents if previous else None,
        version.number,
        now,
        _pull_times(store, slug),
    )
    columns_added = list(previous.columns_added) if previous else []
    if RESOURCES_FIELD[0] not in columns_added:  # once per stream: hidden by hand later, it stays hidden
        if add_view_column(updated.gan.project, *RESOURCES_FIELD):
            summary.columns_added.append(RESOURCES_FIELD[1])
        columns_added.append(RESOURCES_FIELD[0])
    document = GanDocument(updated.gan.tree)
    errors = validate(document.tree)
    if errors:
        raise GanValidationError(errors)

    snapshot = JiraSnapshot(
        stream=slug,
        version=version.number,
        read_at=now,
        jira_url=settings.jira_base_url,
        perimeter=definition.perimeter,
        story_points_field=fetched.field_ids.story_points,
        epic_link_field=fetched.field_ids.epic_link,
        seed_keys=fetched.seed_keys,
        issues=list(fetched.issues.values()),
        users=fetched.users,
    )
    write_new(version.gan, document.to_bytes())
    write_new(version.snapshot, snapshot.model_dump_json(indent=2).encode("utf-8"))
    write_new(version.report, render_template("pull_report.md.j2", summary).encode("utf-8"))
    write_new(
        version.record,
        record_for(
            parse_tree(document.tree),
            slug=slug,
            version=version.number,
            origin=Origin.PULL,
            now=now,
            source=latest.number,
            columns_added=columns_added,
            jira_parents=updated.jira_parents,
        ),
    )
    warning = store.publish_latest(slug, version)
    return PullResult(definition, version, summary, store.latest_link(slug), store.latest_report(slug), warning)


class _Updater:
    def __init__(
        self,
        gan: GanFile,
        definition: StreamDefinition,
        fetched: FetchResult,
        plan: Plan,
        calendar: WorkCalendar,
        today: date,
        jira_url: str,
        summary: PullSummary,
    ) -> None:
        self.gan = gan
        self.definition = definition
        self.issues = fetched.issues
        self.users = fetched.users
        self.plan = plan
        self.planned = plan.by_key()
        self.calendar = calendar
        self.today = today
        self.summary = summary
        self.column_ids = _ensure_columns(gan)
        self.jira_parents: dict[str, str | None] = {}  # moved by hand and kept: their parent on Jira
        self.renderer = TaskRenderer(
            column_ids=self.column_ids,
            issues=fetched.issues,
            today=today,
            calendar=calendar,
            jira_url=jira_url,
            slug=definition.slug,
        )

    def apply(
        self,
        outside: Outside,
        kept: set[tuple[str, str]],
        written_parents: dict[str, str | None] | None,
        version: int,
        now: datetime,
        pull_times: dict[str, list[str]],
    ) -> None:
        _retime_baselines(self.gan, pull_times)
        at = now.astimezone(ROME)
        self.summary.baseline = _add_baseline(self.gan, BEFORE_PULL.format(day=f"{at:%Y-%m-%d}", time=f"{at:%H:%M}"))
        self._rekey(outside.rekeyed)
        tasks_by_key = self.gan.by_key()
        for key, task in tasks_by_key.items():
            if key in self.issues:
                self._update(task, self.issues[key], self.planned[key], kept)
        self._add_new(set(tasks_by_key))
        self._restructure(written_parents)
        self._remove_gone(outside.reasons)
        self._resources()
        self._assignees(kept, set(tasks_by_key))
        _drop_dangling_allocations(self.gan)
        _summarize(self.gan, self.calendar)
        self._final_colors_and_notes()
        dates = _task_dates(self.gan)
        if _baseline_dates(self.gan, self.summary.baseline) == dates:  # nothing moved: the baseline says nothing new
            remove_baseline(self.gan.project, self.summary.baseline)
            self.summary.baseline = ""
        week = week_baseline(self.today)
        weeks = [name for name in self.gan.baselines() if name.startswith("Week ")]
        # the first pull of the week whose dates differ from the latest weekly one: the reference for the weeks after
        if week not in weeks and (not weeks or _baseline_dates(self.gan, weeks[-1]) != dates):
            self.summary.week_baseline = _add_baseline(parse_tree(self.gan.tree), week)
        _set_version_line(self.gan, version, self.today)
        self.summary.total = len(self.gan.by_key())

    # -- existing tasks --------------------------------------------------------------------------------

    def _rekey(self, rekeyed: dict[str, str]) -> None:
        """An issue moved to another project changes key: Jira still answers to the old one."""
        for old_key, task in self.gan.by_key().items():
            if old_key in rekeyed:
                set_custom(task.element, self.column_ids[columns.KEY], rekeyed[old_key])
                self.summary.rekeyed.append((old_key, rekeyed[old_key]))

    def _update(self, task: GanTask, issue: JiraIssue, planned: PlanTask, kept: set[tuple[str, str]]) -> None:
        element = task.element
        if task.name != issue.summary:
            self.summary.renamed.append((issue.key, task.name, issue.summary))
            element.set("name", issue.summary)
        old_status = self.gan.value(task, columns.STATUS)
        if old_status and old_status != issue.status:
            self.summary.status_changes.append((issue.key, old_status, issue.status))
        values = dict(self.renderer.custom_values(planned))
        for name, _ in columns.JIRA_COLUMNS:
            if name not in columns.USER_COLUMNS:
                set_custom(element, self.column_ids[name], values.get(name, ""))

        kept_dates = (issue.key, "start") in kept or (issue.key, "duration") in kept
        is_issue_leaf = all(self.gan.value(child, columns.SEGMENT_OF) for child in task.children)
        if is_issue_leaf and (_facts_decide_dates(issue) or issue.suspensions) and not kept_dates:
            self._replace_segments(task, planned)
            before = _span(task, self.calendar)
            if (task.start, task.duration) != (planned.start, planned.duration) and planned.start is not None:
                element.set("start", planned.start.isoformat())
                element.set("duration", str(planned.duration))
                self.summary.moved.append((issue.key, before, _span(task, self.calendar)))
        elif not issue.is_done:
            self._divergences(task, issue, planned)

        if issue.is_done:
            element.set("complete", "100")
        elif (issue.key, "complete") not in kept:
            element.set("complete", str(planned.complete))

    def _replace_segments(self, task: GanTask, planned: PlanTask) -> None:
        """The parts of an issue split by suspensions are the application's: rewritten at every pull."""
        old = [child for child in task.children if self.gan.value(child, columns.SEGMENT_OF)]
        free_ids = [child.id for child in old]
        for child in old:
            task.element.remove(child.element)
        if not planned.has_segments:
            return
        next_id = self.gan.next_id()
        ids = []
        for _ in planned.children:
            ids.append(free_ids.pop(0) if free_ids else next_id)
            next_id = max(next_id, ids[-1]) + 1
        for index, segment in enumerate(planned.children):
            successors = [(ids[index + 1], segment.lag)] if segment.next_segment is not None else []
            self.renderer.write(task.element, segment, ids[index], successors)

    def _divergences(self, task: GanTask, issue: JiraIssue, planned: PlanTask) -> None:
        """Jira values the `.gan` does not follow for a to-do issue: reported, never applied."""
        if task.is_summary:
            return
        if planned.jira_estimate_days and planned.jira_estimate_days != task.duration:
            self.summary.divergences.append(
                (issue.key, f"Jira estimate {planned.jira_estimate_days} days, Gantt {task.duration} days")
            )
        last_day = _last_day(task, self.calendar)
        if issue.due_date and issue.due_date != last_day:
            self.summary.divergences.append(
                (issue.key, f"Jira due date {issue.due_date.isoformat()}, Gantt end {last_day.isoformat()}")
            )

    # -- the tree ------------------------------------------------------------------------------------

    def _restructure(self, written: dict[str, str | None] | None) -> None:
        """Every issue under its Jira parent, unless moved by hand in the Gantt (then the push writes it to Jira).

        Moved by hand = its parent in the Gantt differs from the one the application wrote in the previous version;
        records older than that have no parents: Jira decides.
        """
        parents = {child.key: parent for parent in self.plan.walk() for child in parent.children if child.key}
        self.gan = parse_tree(self.gan.tree)
        tasks_element = self.gan.project.find("tasks")
        assert tasks_element is not None  # noqa: S101 - checked by the reader
        elements = {key: task.element for key, task in self.gan.by_key().items()}
        for key, element in list(elements.items()):
            if key not in self.issues:
                continue
            above = self._keyed_parent(element)
            planned_parent = parents.get(key)
            jira = planned_parent.key if planned_parent else None
            if above == jira:
                continue
            leaving = above is not None and above not in self.issues  # its parent leaves the stream
            if written is not None and key in written and written[key] != above and not leaving:
                self.summary.kept_moves.append((key, above or "-", jira or "-", jira != written[key]))
                self.jira_parents[key] = jira
                continue
            target = self._target(planned_parent, elements, tasks_element)
            target.append(element)
            now_under = jira or (planned_parent.name if planned_parent else "-")
            self.summary.restructured.append((key, above or "-", now_under))
        self.gan = parse_tree(self.gan.tree)

    def _keyed_parent(self, element: etree._Element) -> str | None:
        key_column = self.column_ids[columns.KEY]
        for ancestor in element.iterancestors("task"):
            for prop in ancestor.findall("customproperty"):
                if prop.get("taskproperty-id") == key_column and prop.get("value"):
                    return prop.get("value")
        return None

    def _remove_gone(self, reasons: dict[str, str]) -> None:
        """Issues no longer in the stream leave the new version, with everything below them."""
        self.gan = parse_tree(self.gan.tree)
        gone = {key: task for key, task in self.gan.by_key().items() if key not in self.issues}
        gone_elements = {id(task.element) for task in gone.values()}
        removed_ids: set[str] = set()
        for task in gone.values():
            element = task.element
            if any(id(ancestor) in gone_elements for ancestor in element.iterancestors("task")):
                continue  # removed with its ancestor
            removed_ids.update(t.get("id", "") for t in element.iter("task"))
            for inner in task.walk():
                inner_key = self.gan.key_of(inner)
                if inner_key and all(r[0] != inner_key for r in self.summary.removed):
                    reason = reasons.get(inner_key, REMOVED_FROM_PERIMETER)
                    self.summary.removed.append((inner_key, inner.name, reason))
            parent = element.getparent()
            if parent is not None:
                parent.remove(element)
        for depend in list(self.gan.project.iter("depend")):
            if depend.get("id") in removed_ids and (holder := depend.getparent()) is not None:
                holder.remove(depend)
        self.gan = parse_tree(self.gan.tree)

    # -- new issues ------------------------------------------------------------------------------------

    def _add_new(self, existing: set[str]) -> None:
        parents = {id(child): parent for parent in self.plan.walk() for child in parent.children}
        added: set[str] = set()
        next_id = self.gan.next_id()
        tasks_element = self.gan.project.find("tasks")
        assert tasks_element is not None  # noqa: S101 - checked by the reader
        elements = {key: task.element for key, task in self.gan.by_key().items()}
        for planned in self.plan.walk():
            key = planned.key
            if key is None or key in existing or key in added:
                continue
            target = self._target(parents.get(id(planned)), elements, tasks_element)
            next_id = self._write(target, planned, next_id, elements, added, existing)
        self._links(elements, added)

    def _target(
        self, parent: PlanTask | None, elements: dict[str, etree._Element], tasks_element: etree._Element
    ) -> etree._Element:
        if parent is None:
            return tasks_element
        if parent.key:
            return elements.get(parent.key, tasks_element)
        group = next((t.element for t in self.gan.roots if t.name == parent.name and not self.gan.key_of(t)), None)
        if group is not None:
            return group
        element = etree.SubElement(
            tasks_element, "task", id=str(self.gan.next_id()), name=NO_EPIC_GROUP, meeting="false",
            start=(parent.start or self.today).isoformat(), duration=str(parent.duration), complete="0", expand="true",
        )  # fmt: skip
        element.set("color", PALETTE[BarStatus.OUTSIDE_JIRA])
        self.gan = parse_tree(self.gan.tree)
        return element

    def _write(
        self,
        parent: etree._Element,
        planned: PlanTask,
        next_id: int,
        elements: dict[str, etree._Element],
        added: set[str],
        existing: set[str],
    ) -> int:
        next_id = max(next_id, self.gan.next_id())
        successors = [(next_id + 1, planned.lag)] if planned.next_segment is not None else []
        element = self.renderer.write(parent, planned, next_id, successors)
        if planned.key:
            elements[planned.key] = element
            added.add(planned.key)
            self.summary.added.append((planned.key, planned.name))
        next_id += 1
        for child in planned.children:
            if child.key is None or (child.key not in existing and child.key not in added):
                next_id = self._write(element, child, next_id, elements, added, existing)
        self.gan = parse_tree(self.gan.tree)
        return next_id

    def _links(self, elements: dict[str, etree._Element], added: set[str]) -> None:
        for link in self.plan.report.links:
            if (link.before in added or link.after in added) and link.before in elements and link.after in elements:
                add_dependency(elements[link.before], int(elements[link.after].get("id", "0")))

    def _resources(self) -> None:
        """Everyone assignable in the projects becomes a resource; existing resources are never removed."""
        known = {r.get("name") for r in self.gan.project.iter("resource")}
        for user in self.users:
            if user.display_name not in known:
                ensure_resource(self.gan, user.display_name)
                self.summary.resources_added.append(user.display_name)

    def _assignees(self, kept: set[tuple[str, str]], existing: set[str]) -> None:
        """The resource allocated to an issue follows the Jira assignee, unless changed in the Gantt and not pushed."""
        self.gan = parse_tree(self.gan.tree)
        for key, task in self.gan.by_key().items():
            issue = self.issues.get(key)
            if issue is None or (key, "assignee") in kept:
                continue
            current = assignee_of(self.gan, task)
            if current != issue.assignee:
                set_assignee(self.gan, task, issue.assignee)
                if key in existing:
                    self.summary.assignee_changes.append((key, current or "-", issue.assignee or "-"))

    # -- colors, notes ---------------------------------------------------------------------------------

    def _final_colors_and_notes(self) -> None:
        """Colors and the application part of the notes, from the final dates; colors chosen by hand stay."""
        self.gan = parse_tree(self.gan.tree)
        for key, task in self.gan.by_key().items():
            issue = self.issues.get(key)
            proxy = PlanTask(
                name=task.name,
                issue=issue,
                start=task.start,
                duration=task.duration,
                complete=task.complete,
                review=review_plan(self.gan, task),
                estimate_source=self.planned[key].estimate_source if key in self.planned else "",
            )
            if task.color.lower() in APPLICATION_COLORS or not task.color:
                task.element.set("color", self.renderer.color(proxy))
            note = task.note
            app_lines = self.renderer.app_notes(proxy)
            set_notes(task.element, notes.compose(note.user_text, app_lines))
            was_flagged = any(line.startswith(FLAG_NOTE_TITLE) for line in note.app_lines)
            flag_line = next((line for line in app_lines if line.startswith(FLAG_NOTE_TITLE)), None)
            if flag_line and not was_flagged:
                self.summary.flags_added.append((key, flag_line))
            elif was_flagged and not flag_line:
                self.summary.flags_removed.append(key)
            if issue is None:
                continue
            status = bar_status(proxy, self.issues, self.today, self.calendar)
            if status in (BarStatus.BLOCKED, BarStatus.LATE):
                self.summary.red.append((status.value, key, issue.summary))
            if flag_line:
                self.summary.flagged.append((key, issue.summary, flag_line))
            if reasons := risk_reasons(proxy, self.today, self.calendar):
                self.summary.at_risk.append((key, issue.summary, reasons))


def _snapshot_keys(version: VersionFiles) -> list[str]:
    if not version.snapshot.exists():
        return []
    return [issue.key for issue in JiraSnapshot.model_validate_json(version.snapshot.read_bytes()).issues]


def _outside(client: JiraClient, fetched: FetchResult, definition: StreamDefinition, known: list[str]) -> Outside:
    """Where the issues not returned by the fetch went; stops on one that should have been returned."""
    outside = Outside()
    missing: list[str] = []
    excluded = set(definition.perimeter.exclude)
    absent = [key for key in known if key not in fetched.issues]
    for key, issue in lookup_issues(client, absent, fetched.field_ids, definition.workflow).items():
        if issue is None:
            outside.reasons[key] = NO_LONGER_IN_JIRA
            continue
        if issue.key != key and issue.key in fetched.issues:
            outside.rekeyed[key] = issue.key
            continue
        parent = issue.parent_key if issue.kind is IssueKind.SUBTASK else issue.epic_key
        if key in excluded or issue.key in excluded or (issue.parent_key or "") in excluded:
            outside.reasons[key] = "excluded from the stream"
        elif parent in fetched.expanded and parent in fetched.issues:
            missing.append(f"{key} (under {parent})")
        elif parent and parent not in fetched.issues:
            outside.reasons[key] = f"moved under {parent}, outside the stream"
        else:
            outside.reasons[key] = REMOVED_FROM_PERIMETER
    if missing:
        raise IncompleteReadError(missing)
    return outside


def _drop_dangling_allocations(gan: GanFile) -> None:
    """Allocations of tasks that no longer exist (e.g. segments rewritten by the pull)."""
    ids = {str(task.id) for task in parse_tree(gan.tree).tasks()}
    allocations = gan.project.find("allocations")
    for allocation in list(allocations if allocations is not None else []):
        if allocation.get("task-id") not in ids:
            allocations.remove(allocation)  # type: ignore[union-attr]


def _facts_decide_dates(issue: JiraIssue) -> bool:
    """Started, ready, released or discarded issues are placed by Jira's history, not by planning."""
    return issue.is_done or (issue.started_at is not None and issue.current_phase in STARTED_PHASES)


def _ensure_columns(gan: GanFile) -> dict[str, str]:
    """Column ids by canonical name. Columns with an older name are renamed (same id); missing ones are added."""
    properties = gan.project.find("tasks/taskproperties")
    assert properties is not None  # noqa: S101 - the reader requires <tasks>
    ids = dict(gan.column_ids)
    custom = [p for p in properties.findall("taskproperty") if p.get("type") == "custom"]
    for prop in custom:
        name = next((n for n, column_id in ids.items() if column_id == prop.get("id")), None)
        if name is not None and prop.get("name") != name:
            prop.set("name", name)
            for field_element in gan.project.iter("field"):
                if field_element.get("id") == prop.get("id"):
                    field_element.set("name", name)
    used = {int(i[3:]) for p in properties.findall("taskproperty") if (i := p.get("id", "")).startswith("tpc")}
    for name, value_type in columns.JIRA_COLUMNS:
        if name not in ids:
            number = max(used, default=-1) + 1
            used.add(number)
            ids[name] = f"tpc{number}"
            etree.SubElement(properties, "taskproperty", id=ids[name], name=name, type="custom", valuetype=value_type)
    gan.column_ids = ids
    return ids


def _pull_times(store: StreamStore, slug: str) -> dict[str, list[str]]:
    """The times ("HH:MM") of the pulls of each day, in order, from the version records."""
    times: dict[str, list[str]] = {}
    for version in store.versions(slug):
        record = version.read_record()
        if record is not None and record.origin is Origin.PULL:
            at = record.created_at.astimezone(ROME)
            times.setdefault(at.date().isoformat(), []).append(f"{at:%H:%M}")
    return times


def _retime_baselines(gan: GanFile, pull_times: dict[str, list[str]]) -> None:
    """Adds the time to "Before pull YYYY-MM-DD" and "Before pull YYYY-MM-DD (n)", written by older versions: the
    time of the first (or n-th) pull of that day."""
    existing = set(gan.baselines())
    for baseline in gan.project.findall("previous/previous-tasks"):
        match = _UNTIMED_BEFORE_PULL.match(baseline.get("name", ""))
        times = pull_times.get(match["day"], []) if match else []
        n = int(match["n"] or 1) if match else 0
        if match and len(times) >= n:
            name = BEFORE_PULL.format(day=match["day"], time=times[n - 1])
            if name not in existing:
                baseline.set("name", name)
                existing.add(name)


def _add_baseline(gan: GanFile, name: str) -> str:
    """A baseline with the current dates of every task; a name already taken (same minute) gets a number."""
    existing = set(gan.baselines())
    unique, n = name, 2
    while unique in existing:
        unique, n = f"{name} ({n})", n + 1
    previous = gan.project.find("previous")
    if previous is None:
        previous = etree.Element("previous")
        roles = gan.project.find("roles")
        if roles is not None:
            roles.addprevious(previous)
        else:
            gan.project.append(previous)
    baseline = etree.SubElement(previous, "previous-tasks", attrib={"name": unique})
    for task in gan.tasks():
        etree.SubElement(
            baseline,
            "previous-task",
            attrib={
                "id": str(task.id),
                "start": task.start.isoformat(),
                "duration": str(task.duration),
                "meeting": task.element.get("meeting", "false"),
                "super": "true" if task.is_summary else "false",
            },
        )
    return unique


def _task_dates(gan: GanFile) -> dict[str, tuple[str, str, str]]:
    """The dates a baseline would keep of every task: id → start, duration, milestone."""
    return {
        str(task.id): (task.start.isoformat(), str(task.duration), task.element.get("meeting", "false"))
        for task in gan.tasks()
    }


def _baseline_dates(gan: GanFile, name: str) -> dict[str, tuple[str, str, str]]:
    for baseline in gan.project.findall("previous/previous-tasks"):
        if baseline.get("name") == name:
            return {
                t.get("id", ""): (t.get("start", ""), t.get("duration", ""), t.get("meeting", "false"))
                for t in baseline.findall("previous-task")
            }
    return {}


def _summarize(gan: GanFile, calendar: WorkCalendar) -> None:
    """Summary tasks span their children, as GanttProject computes them."""
    fresh = parse_tree(gan.tree)

    def visit(task: GanTask) -> tuple[date, date, int, int]:
        end = calendar.add(task.start, task.duration)
        if not task.children:
            return task.start, end, task.complete, max(task.duration, 1)
        spans = [visit(child) for child in task.children]
        start, end = min(s[0] for s in spans), max(s[1] for s in spans)
        weight = sum(s[3] for s in spans)
        complete = round(sum(s[2] * s[3] for s in spans) / weight)
        duration = calendar.count(start, end)
        task.element.set("start", start.isoformat())
        task.element.set("duration", str(duration))
        task.element.set("complete", str(complete))
        return start, end, complete, max(duration, 1)

    for root in fresh.roots:
        visit(root)


def _set_version_line(gan: GanFile, version: int, today: date) -> None:
    description = gan.project.find("description")
    line = f"Version: v{version:03d} of {today.isoformat()}"
    if description is None:
        return
    text = description.text or ""
    description.text = etree.CDATA(_VERSION_LINE.sub(line, text) if _VERSION_LINE.search(text) else f"{text}\n{line}")


def _last_day(task: GanTask, calendar: WorkCalendar) -> date:
    return calendar.previous_workday(calendar.add(task.start, task.duration)) if task.duration > 0 else task.start


def _span(task: GanTask, calendar: WorkCalendar) -> str:
    return f"{task.start.isoformat()} → {_last_day(task, calendar).isoformat()}"
