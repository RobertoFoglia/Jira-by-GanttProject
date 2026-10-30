"""Feature 1: creating a stream from Jira, with its first `.gan` version (v001).

Everything is prepared in memory (Jira read, plan, validated `.gan`, snapshot, report); the files are written only at
the end, and only new files.
"""

from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

from jira_gantt.config import Settings
from jira_gantt.gan import GanValidationError, build_gan, validate
from jira_gantt.gan.builder import RESOURCES_COLUMN
from jira_gantt.gan.reader import parse_tree
from jira_gantt.jira.client import JiraClient
from jira_gantt.models.snapshot import JiraSnapshot
from jira_gantt.models.stream import Perimeter, StreamDefinition
from jira_gantt.models.version import Origin
from jira_gantt.services.fetch import fetch_stream_issues
from jira_gantt.services.plan import build_plan
from jira_gantt.services.report import CreationSummary, render_creation_report
from jira_gantt.services.streams import StreamError, StreamStore, slugify, write_new
from jira_gantt.services.versions import record_for
from jira_gantt.workdays import WorkCalendar


@dataclass(frozen=True)
class CreateStreamRequest:
    name: str
    perimeter: Perimeter
    slug: str | None = None
    description: str = ""
    start_date: date | None = None


@dataclass(frozen=True)
class CreateStreamResult:
    definition: StreamDefinition
    gan: Path
    snapshot: Path
    report: Path
    summary: CreationSummary
    latest: Path
    latest_report: Path
    latest_warning: str | None = None


def create_stream(
    request: CreateStreamRequest, *, client: JiraClient, settings: Settings, now: datetime
) -> CreateStreamResult:
    store = StreamStore(settings.streams_dir)
    definition = StreamDefinition(
        slug=request.slug or slugify(request.name),
        name=request.name,
        description=request.description,
        perimeter=request.perimeter,
        start_date=request.start_date,
        created_at=now,
    )
    if store.exists(definition.slug):
        raise StreamError(f"stream '{definition.slug}' already exists: use `update` for a new version")

    fetched = fetch_stream_issues(client, definition.perimeter, definition.workflow)
    if not fetched.issues:
        raise StreamError("the perimeter contains no Jira issues: no stream created")

    calendar = WorkCalendar()
    start = request.start_date or now.date()
    plan = build_plan(fetched.issues, start, calendar, settings.hours_per_day)
    version = store.next_version(definition.slug, now.date())
    document = build_gan(
        plan,
        stream=definition,
        version=version.number,
        created=now.date(),
        jira_url=settings.jira_base_url,
        calendar=calendar,
        people=[user.display_name for user in fetched.users],
    )
    errors = validate(document.tree)
    if errors:
        raise GanValidationError(errors)

    snapshot = JiraSnapshot(
        stream=definition.slug,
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
    summary = CreationSummary.of(definition, version, plan, fetched.warnings, start, calendar)
    report = render_creation_report(summary)

    store.create_directory(definition)
    write_new(version.gan, document.to_bytes())
    write_new(version.snapshot, snapshot.model_dump_json(indent=2).encode("utf-8"))
    write_new(version.report, report.encode("utf-8"))
    record = record_for(
        parse_tree(document.tree),
        slug=definition.slug,
        version=version.number,
        origin=Origin.CREATE,
        now=now,
        source=None,
        columns_added=[RESOURCES_COLUMN],  # already in the table of a new stream
    )
    write_new(version.record, record)
    warning = store.publish_latest(definition.slug, version)
    return CreateStreamResult(
        definition,
        version.gan,
        version.snapshot,
        version.report,
        summary,
        store.latest_link(definition.slug),
        store.latest_report(definition.slug),
        warning,
    )
