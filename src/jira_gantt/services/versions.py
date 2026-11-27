"""Versions of a stream: planning state, changes not yet written to Jira, list and rollback.

A rollback never deletes anything: it adds a new version identical to an older one.
"""

from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

from jira_gantt.gan.assignment import assignee_of
from jira_gantt.gan.builder import CREATION_BASELINE
from jira_gantt.gan.reader import GanFile, read_gan
from jira_gantt.models.version import Origin, PlannedTask, VersionRecord
from jira_gantt.services.streams import StreamError, StreamStore, VersionFiles, write_new


@dataclass(frozen=True)
class PlanningChange:
    key: str
    field: str
    before: str
    after: str

    def describe(self) -> str:
        return f"{self.key}: {self.field} {self.before} → {self.after}"


@dataclass(frozen=True)
class VersionInfo:
    label: str
    day: date
    origin: str
    source: str
    tasks: int
    baselines: list[str]
    pushed: list[datetime]


def planning_state(gan: GanFile) -> dict[str, PlannedTask]:
    """Start, duration, completion and assignee of every task linked to Jira."""
    return {
        key: PlannedTask(
            start=task.start, duration=task.duration, complete=task.complete, assignee=assignee_of(gan, task)
        )
        for key, task in gan.by_key().items()
    }


def planning_base(store: StreamStore, slug: str, version: VersionFiles, gan: GanFile) -> dict[str, PlannedTask]:
    """The planning Jira already knows for this version: the last push of it, otherwise what the application wrote.

    Versions created before records existed fall back to the "Stream created" baseline (dates only).
    """
    pushes = [record for _, record in store.pushes(slug) if record.version == version.number]
    if pushes:
        return pushes[-1].tasks
    record = version.read_record()
    if record is not None:
        return record.tasks
    baseline = gan.baseline(CREATION_BASELINE)
    by_id = gan.by_id()
    base = {}
    for key, task in gan.by_key().items():
        if task.id in baseline and task.id in by_id:
            start, duration = baseline[task.id]
            base[key] = PlannedTask(start=start, duration=duration, complete=task.complete)
    return base


def planning_changes(current: dict[str, PlannedTask], base: dict[str, PlannedTask]) -> list[PlanningChange]:
    changes = []
    for key, now in current.items():
        before = base.get(key)
        if before is None:
            continue
        fields = ["start", "duration", "complete"]
        if "assignee" in before.model_fields_set:  # records written before assignees were tracked have none
            fields.append("assignee")
        for field in fields:
            old, new = getattr(before, field), getattr(now, field)
            if old != new:
                changes.append(PlanningChange(key, field, str(old), str(new)))
    return changes


def record_for(
    gan: GanFile,
    *,
    slug: str,
    version: int,
    origin: Origin,
    now: datetime,
    source: int | None,
    columns_added: list[str] | None = None,
    jira_parents: dict[str, str | None] | None = None,
) -> bytes:
    """`jira_parents`: issues moved by hand in the Gantt and not on Jira yet, with their parent on Jira. Recorded as
    written, so the push still sees them as moves to write."""
    record = VersionRecord(
        stream=slug,
        version=version,
        origin=origin,
        created_at=now,
        source_version=source,
        tasks=planning_state(gan),
        columns_added=columns_added or [],
        parents=gan.parent_keys() | (jira_parents or {}),
    )
    return record.model_dump_json(indent=2).encode("utf-8")


def list_versions(store: StreamStore, slug: str) -> list[VersionInfo]:
    if not store.exists(slug):
        raise StreamError(f"stream '{slug}' does not exist in {store.root}")
    pushes = store.pushes(slug)
    infos = []
    for version in store.versions(slug):
        record = version.read_record()
        gan = read_gan(version.gan)
        infos.append(
            VersionInfo(
                label=version.label,
                day=version.day,
                origin=record.origin.value if record else "create",
                source=f"v{record.source_version:03d}" if record and record.source_version else "",
                tasks=len(gan.tasks()),
                baselines=gan.baselines(),
                pushed=[push.pushed_at for _, push in pushes if push.version == version.number],
            )
        )
    return infos


@dataclass(frozen=True)
class RollbackResult:
    version: VersionFiles
    latest: Path
    latest_warning: str | None = None


def rollback(store: StreamStore, slug: str, label: str, now: datetime) -> RollbackResult:
    """Adds a new version identical to an older one; nothing is deleted."""
    source = store.version(slug, label)
    columns_added = _columns_added(store, slug)  # before the new version exists
    target = store.next_version(slug, now.date())
    gan = read_gan(source.gan)
    write_new(target.gan, source.gan.read_bytes())
    if source.snapshot.exists():
        write_new(target.snapshot, source.snapshot.read_bytes())
    write_new(
        target.record,
        record_for(
            gan,
            slug=slug,
            version=target.number,
            origin=Origin.ROLLBACK,
            now=now,
            source=source.number,
            columns_added=columns_added,
        ),
    )
    report = f"# {slug} — {target.label} of {target.day.isoformat()}\n\nRollback: copy of {source.label}.\n"
    write_new(target.report, report.encode("utf-8"))
    warning = store.publish_latest(slug, target)
    return RollbackResult(target, store.latest_link(slug), warning)


def _columns_added(store: StreamStore, slug: str) -> list[str]:
    """The columns already added once to the task table, as recorded by the latest version."""
    record = store.latest(slug).read_record()
    return list(record.columns_added) if record else []
