"""Funzionalità 1: creazione di uno stream da Jira, con la sua prima versione del `.gan` (v001).

Tutto si prepara in memoria (lettura di Jira, piano, `.gan` convalidato, fotografia, report); solo alla fine si
scrivono i file, e solo file nuovi.
"""

from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

from jira_gantt.config import Settings
from jira_gantt.gan import GanValidationError, build_gan, validate
from jira_gantt.jira.client import JiraClient
from jira_gantt.models.snapshot import JiraSnapshot
from jira_gantt.models.stream import Perimeter, StreamDefinition
from jira_gantt.services.fetch import fetch_stream_issues
from jira_gantt.services.plan import build_plan
from jira_gantt.services.report import CreationSummary, render_creation_report
from jira_gantt.services.streams import StreamError, StreamStore, slugify, write_new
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


def create_stream(
    request: CreateStreamRequest, *, client: JiraClient, settings: Settings, now: datetime
) -> CreateStreamResult:
    store = StreamStore(settings.streams_dir)
    definition = StreamDefinition(
        slug=request.slug or slugify(request.name),
        nome=request.name,
        descrizione=request.description,
        perimetro=request.perimeter,
        data_partenza=request.start_date,
        creato_il=now,
    )
    if store.exists(definition.slug):
        raise StreamError(f"lo stream «{definition.slug}» esiste già: per una nuova versione usare `aggiorna`")

    fetched = fetch_stream_issues(client, definition.perimeter)
    if not fetched.issues:
        raise StreamError("il perimetro non contiene issue su Jira: nessuno stream creato")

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
    )
    summary = CreationSummary.of(definition, version, plan, fetched.warnings, start, calendar)
    report = render_creation_report(summary)

    store.create_directory(definition)
    write_new(version.gan, document.to_bytes())
    write_new(version.snapshot, snapshot.model_dump_json(indent=2).encode("utf-8"))
    write_new(version.report, report.encode("utf-8"))
    return CreateStreamResult(definition, version.gan, version.snapshot, version.report, summary)
