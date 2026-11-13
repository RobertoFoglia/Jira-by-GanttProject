"""Push: the planning decided in the latest `.gan` written back to Jira, always in two steps.

1. Preview, without writes: for every task with a Jira ID whose issue is not over (ready, released, discarded), the
   values the Gantt would write compared with the current ones on Jira:
   - start → Target start and Start Date; end (last working day, the end in GanttProject is exclusive) → Due date
     and Target end;
   - only for issues without child issues: remaining estimate = working days × (100 − % complete) / 100 × hours per
     day (for an issue in review, the working days of development and test, never the wait for the test); the
     original estimate only if empty on Jira. Stories with sub-tasks get dates only, so Jira does not count
     the estimates twice.
   - the assignee: the resource allocated in GanttProject (Jira display name), when different from Jira's; the name
     is resolved among the users assignable to the issue, and an unknown or ambiguous name is skipped. A task without
     resources never unassigns the issue.
   - the epic of a story or task moved by hand in the Gantt (its parent differs from the one the application wrote
     in this version, `.plan.json`) → Epic Link; moved outside every epic, the Epic Link is removed. A sub-task moved
     by hand is listed to be moved on Jira by hand: the REST API of Jira Data Center cannot change its parent.
   Values changed on Jira since the last pull are marked: the `.gan` wins anyway. Issues still "to estimate" with
   the provisional duration the application gave them are skipped: missing estimates are never invented, they are
   pushed once planned by hand.
2. Apply, after confirmation: one issue at a time, then a log `push-YYYY-MM-DD-vNNN.md` and the planning written
   (`.json`), which the next pull uses to know that these changes are on Jira.
"""

from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any

from jira_gantt.config import Settings
from jira_gantt.gan import columns
from jira_gantt.gan.assignment import assignee_of, work_tasks
from jira_gantt.gan.reader import GanFile, GanTask, read_gan
from jira_gantt.gan.review import task_window
from jira_gantt.jira.client import JiraClient, PlanningFields, PlanningUpdate
from jira_gantt.jira.errors import JiraError
from jira_gantt.jira.mapping import FieldIds, resolve_field_ids, status_category
from jira_gantt.models.jira import DONE_PHASES, IssueKind, JiraIssue, Phase
from jira_gantt.models.snapshot import JiraSnapshot
from jira_gantt.models.version import PushRecord
from jira_gantt.services.fetch import BATCH, JQL_BY_KEY
from jira_gantt.services.plan import EstimateSource
from jira_gantt.services.status_report import Attention, attention
from jira_gantt.services.streams import StreamStore, VersionFiles, write_new
from jira_gantt.services.versions import planning_base, planning_state
from jira_gantt.workdays import WorkCalendar

EPIC_FIELD = "Epic"


@dataclass(frozen=True)
class PushChange:
    key: str
    field: str
    jira_value: str
    new_value: str
    changed_on_jira: bool = False


@dataclass
class PushPreview:
    slug: str
    version: VersionFiles
    fields: PlanningFields
    changes: list[PushChange] = field(default_factory=list)
    updates: dict[str, PlanningUpdate] = field(default_factory=dict)
    skipped: list[tuple[str, str]] = field(default_factory=list)
    missing_fields: list[str] = field(default_factory=list)
    attention: Attention = field(default_factory=Attention)
    report: Path | None = None  # the report of the latest version, to check before writing
    manual_moves: list[tuple[str, str, str]] = field(default_factory=list)  # sub-task, parent on Jira, in the Gantt

    @property
    def issues(self) -> list[str]:
        return list(self.updates)

    @property
    def attention_points(self) -> int:
        """Blocked, late and at-risk issues, moves to another epic and sub-tasks to move by hand: always confirmed."""
        moves = sum(1 for change in self.changes if change.field == EPIC_FIELD)
        return len(self.attention.red) + len(self.attention.at_risk) + len(self.manual_moves) + moves


@dataclass(frozen=True)
class PushResult:
    log: str
    written: list[str]
    failed: list[tuple[str, str]]
    latest_log: str = ""  # copy of the log in the stream folder, the one to read


def preview_push(slug: str, *, client: JiraClient, settings: Settings, today: date | None = None) -> PushPreview:
    """`today` decides what is late or at risk (by default the date of the version)."""
    store = StreamStore(settings.streams_dir)
    definition = store.load(slug)
    version = store.latest(slug)
    gan = read_gan(version.gan)
    ids = resolve_field_ids(client.fields())
    fields = PlanningFields(
        target_start=ids.target_start, target_end=ids.target_end, start_date=ids.start_date, epic_link=ids.epic_link
    )
    report = store.latest_report(slug)
    preview = PushPreview(
        slug,
        version,
        fields,
        attention=attention(version, today or version.day),
        report=report if report.exists() else version.report,
    )
    preview.missing_fields = [
        name
        for name, field_id in (
            ("Target start", ids.target_start),
            ("Target end", ids.target_end),
            ("Start Date", ids.start_date),
        )
        if field_id is None
    ]
    snapshot = _snapshot(version)
    base = planning_base(store, slug, version, gan)
    current = _current(client, list(gan.by_key()), ids)
    users = _UserResolver(client, current, _snapshot_users(version))
    calendar = WorkCalendar()
    moved = _moved_by_hand(gan, version, snapshot)
    for key, task in gan.by_key().items():
        raw = current.get(key)
        if raw is None:
            preview.skipped.append((key, "not found on Jira"))
            continue
        status = raw.get("status") or {}
        phase = definition.workflow.phase_of(str(status.get("name", "")), status_category(status))
        if phase in DONE_PHASES:
            preview.skipped.append((key, f"{phase.value}: not touched"))
            continue
        move = moved.get(key)
        if isinstance(move, _SubtaskMove):
            jira_parent = str((raw.get("parent") or {}).get("key") or "-")
            if jira_parent != move.parent:
                preview.manual_moves.append((key, jira_parent, move.parent))
            move = None
        elif isinstance(move, _Unrepresentable):
            preview.skipped.append((key, f"under {move.parent} in the Gantt: Jira puts a story only under an epic"))
            move = None
        source = gan.value(task, columns.ESTIMATE_SOURCE)
        planned = base.get(key)
        # without a reference (older versions) the duration cannot be told apart from the provisional one
        untouched = planned is None or (planned.start, planned.duration) == (task.start, task.duration)
        provisional = EstimateSource.OLD_NAMES.get(source, source) == EstimateSource.TO_ESTIMATE and untouched
        if provisional:
            preview.skipped.append((key, "to estimate: provisional duration, plan it in the Gantt first"))
        _compare(
            preview, key, task, gan, raw, ids, snapshot.get(key), calendar, settings.hours_per_day,
            planning=not provisional, users=users, epic=move,
        )  # fmt: skip
    return preview


def apply_push(preview: PushPreview, *, client: JiraClient, settings: Settings, now: datetime) -> PushResult:
    store = StreamStore(settings.streams_dir)
    written: list[str] = []
    failed: list[tuple[str, str]] = []
    for key, update in preview.updates.items():
        try:
            client.update_planning(key, update, preview.fields)
            written.append(key)
        except JiraError as exc:
            failed.append((key, str(exc)))

    gan = read_gan(preview.version.gan)
    state = planning_state(gan)
    base = planning_base(store, preview.slug, preview.version, gan)
    for key, _ in failed:  # not on Jira: the next pull must still see them as changes not pushed
        if key in base:
            state[key] = base[key]
        else:
            state.pop(key, None)
    store.move_to_history(preview.slug)
    log_path, record_path = store.next_push_files(preview.slug, now.date(), preview.version.number)
    record = PushRecord(stream=preview.slug, version=preview.version.number, pushed_at=now, tasks=state)
    write_new(record_path, record.model_dump_json(indent=2).encode("utf-8"))
    write_new(log_path, _log(preview, now, written, failed).encode("utf-8"))
    latest = store.publish_copy(preview.slug, log_path, "push")
    return PushResult(str(log_path), written, failed, str(latest))


@dataclass(frozen=True)
class _SubtaskMove:
    parent: str  # in the Gantt


@dataclass(frozen=True)
class _Unrepresentable:
    parent: str  # a story under a story: no Epic Link expresses it


def _moved_by_hand(
    gan: GanFile, version: VersionFiles, issues: dict[str, JiraIssue]
) -> dict[str, "str | _SubtaskMove | _Unrepresentable"]:
    """Issues whose parent in the Gantt differs from the one the application wrote: for a story or task the epic it
    is under now ("" outside every epic). Versions written before parents were recorded have no moves."""
    record = version.read_record()
    if record is None or record.parents is None:
        return {}
    written = record.parents
    parents = gan.parent_keys()
    moves: dict[str, str | _SubtaskMove | _Unrepresentable] = {}
    for key, parent in parents.items():
        issue = issues.get(key)
        if key not in written or written[key] == parent or issue is None or issue.kind is IssueKind.EPIC:
            continue
        if issue.kind is IssueKind.SUBTASK:
            moves[key] = _SubtaskMove(parent or "-")
            continue
        above = issues.get(parent) if parent else None
        if parent and (above is None or above.kind is not IssueKind.EPIC):
            moves[key] = _Unrepresentable(parent)
            continue
        moves[key] = parent or ""
    return moves


def _current(client: JiraClient, keys: list[str], ids: FieldIds) -> dict[str, dict[str, Any]]:
    wanted = ["status", "assignee", "duedate", "timeestimate", "timeoriginalestimate", "parent"]
    wanted += [i for i in (ids.target_start, ids.target_end, ids.start_date, ids.epic_link) if i]
    found: dict[str, dict[str, Any]] = {}
    for start in range(0, len(keys), BATCH):
        batch = keys[start : start + BATCH]
        for raw in client.search(JQL_BY_KEY.format(keys=", ".join(batch)), wanted, lenient=True):
            found[str(raw["key"])] = raw.get("fields") or {}
    return found


def _snapshot_users(version: VersionFiles) -> dict[str, str]:
    """Display name (case-folded) → username of the people read with the version."""
    if not version.snapshot.exists():
        return {}
    snapshot = JiraSnapshot.model_validate_json(version.snapshot.read_bytes())
    return {user.display_name.casefold(): user.name for user in snapshot.users}


def _snapshot(version: VersionFiles) -> dict[str, JiraIssue]:
    if not version.snapshot.exists():
        return {}
    snapshot = JiraSnapshot.model_validate_json(version.snapshot.read_bytes())
    return {issue.key: issue for issue in snapshot.issues}


def _compare(
    preview: PushPreview,
    key: str,
    task: GanTask,
    gan: GanFile,
    raw: dict[str, Any],
    ids: FieldIds,
    read: JiraIssue | None,
    calendar: WorkCalendar,
    hours_per_day: int,
    *,
    planning: bool,
    users: "_UserResolver",
    epic: str | None = None,
) -> None:
    segments = [child for child in task.children if gan.value(child, columns.SEGMENT_OF)]
    has_child_issues = len(segments) < len(task.children)
    last_day = calendar.previous_workday(calendar.add(task.start, task.duration)) if task.duration > 0 else task.start
    work_days = sum(s.duration for s in segments) if segments else task.duration
    in_review = read is not None and read.current_phase is Phase.IN_REVIEW
    if not segments and (window := task_window(gan, task, in_review, calendar)) is not None:
        # development and test only: the wait for the test is not work
        work_days = calendar.count(task.start, window.dev_end) + calendar.count(window.test_start, window.test_end)

    values: dict[str, Any] = {}
    changes: list[PushChange] = []

    def check(name: str, attribute: str, jira: str, new: str, changed_on_jira: bool = False) -> None:
        if jira != new:
            changes.append(PushChange(key, name, jira or "-", new, changed_on_jira))
            values[attribute] = new

    gan_assignee = assignee_of(gan, task) if work_tasks(gan, task) else None
    jira_assignee = (raw.get("assignee") or {}).get("displayName")
    if gan_assignee and gan_assignee != jira_assignee:
        username = users.resolve(key, gan_assignee)
        if username is None:
            preview.skipped.append((key, f"assignee '{gan_assignee}' not found among the users assignable on Jira"))
        else:
            changed = read is not None and read.assignee != jira_assignee
            changes.append(PushChange(key, "Assignee", jira_assignee or "-", gan_assignee, changed))
            values["assignee_username"] = username
    if epic is not None:  # moved by hand to another epic ("" outside every epic)
        if ids.epic_link is None:
            preview.skipped.append((key, 'moved to another epic, but the "Epic Link" field is not known on this Jira'))
        else:
            jira_epic = str(raw.get(ids.epic_link) or "")
            if epic != jira_epic:
                changed = read is not None and (read.epic_key or "") != jira_epic
                changes.append(PushChange(key, EPIC_FIELD, jira_epic or "-", epic or "(no epic)", changed))
                values["epic_key"] = epic
    if not planning:
        _record(preview, key, changes, values)
        return

    jira_due = str(raw.get("duedate") or "")
    read_due = read.due_date.isoformat() if read and read.due_date else ""
    check("Due date", "due_date", jira_due, last_day.isoformat(), read is not None and jira_due != read_due)
    for name, attribute, field_id, new in (
        ("Target start", "target_start", ids.target_start, task.start),
        ("Target end", "target_end", ids.target_end, last_day),
        ("Start Date", "start_date", ids.start_date, task.start),
    ):
        if field_id:
            check(name, attribute, str(raw.get(field_id) or "")[:10], new.isoformat())
    if not has_child_issues:
        remaining = round(work_days * (100 - task.complete) / 100 * hours_per_day)
        jira_remaining = raw.get("timeestimate")
        read_remaining = read.remaining_estimate_s if read else None
        check(
            "Remaining estimate",
            "remaining_hours",
            f"{round(jira_remaining / 3600)}h" if jira_remaining is not None else "",
            f"{remaining}h",
            read is not None and jira_remaining != read_remaining,
        )
        if not raw.get("timeoriginalestimate"):
            check("Original estimate", "original_hours", "", f"{work_days * hours_per_day}h")

    _record(preview, key, changes, values)


def _record(preview: PushPreview, key: str, changes: list[PushChange], values: dict[str, Any]) -> None:
    if not changes:
        return
    preview.changes.extend(changes)
    preview.updates[key] = PlanningUpdate(
        due_date=_day(values.get("due_date")),
        target_start=_day(values.get("target_start")),
        target_end=_day(values.get("target_end")),
        start_date=_day(values.get("start_date")),
        remaining_hours=_hours(values.get("remaining_hours")),
        original_hours=_hours(values.get("original_hours")),
        assignee_username=values.get("assignee_username"),
        epic_key=values.get("epic_key"),
    )


class _UserResolver:
    """Gantt resource name (Jira display name) → Jira username: from the issues read, else a search on Jira."""

    def __init__(self, client: JiraClient, current: dict[str, dict[str, Any]], people: dict[str, str]) -> None:
        self.client = client
        self.known: dict[str, str] = dict(people)
        for fields in current.values():
            assignee = fields.get("assignee") or {}
            if assignee.get("displayName") and assignee.get("name"):
                self.known[str(assignee["displayName"]).casefold()] = str(assignee["name"])

    def resolve(self, key: str, name: str) -> str | None:
        if (username := self.known.get(name.casefold())) is not None:
            return username
        matches = {
            str(user["name"])
            for user in self.client.assignable_users(key, name)
            if name.casefold() in (str(user.get("displayName", "")).casefold(), str(user.get("name", "")).casefold())
        }
        return matches.pop() if len(matches) == 1 else None


def _day(value: str | None) -> date | None:
    return date.fromisoformat(value) if value else None


def _hours(value: str | None) -> int | None:
    return int(value.removesuffix("h")) if value else None


def _log(preview: PushPreview, now: datetime, written: list[str], failed: list[tuple[str, str]]) -> str:
    lines = [
        f"# Push of {preview.slug} {preview.version.label} — {now:%Y-%m-%d %H:%M}",
        "",
        f"Issues written: {len(written)}; failed: {len(failed)}.",
        "",
        "| Issue | Field | Jira before | Written | Note |",
        "|---|---|---|---|---|",
    ]
    for change in preview.changes:
        if change.key in written:
            note = "changed on Jira after the last pull: overwritten" if change.changed_on_jira else ""
            lines.append(f"| {change.key} | {change.field} | {change.jira_value} | {change.new_value} | {note} |")
    if failed:
        lines += ["", "## Failed", ""]
        lines += [f"- {key}: {error}" for key, error in failed]
    if preview.manual_moves:
        lines += ["", "## To move by hand on Jira", ""]
        lines += [f"- {key}: sub-task of {now} on Jira, of {to} in the Gantt" for key, now, to in preview.manual_moves]
    if preview.skipped:
        lines += ["", "## Not touched", ""]
        lines += [f"- {key}: {reason}" for key, reason in preview.skipped]
    return "\n".join(lines) + "\n"
