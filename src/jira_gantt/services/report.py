"""The `.diff.md` report of a version, generated from a Jinja2 template in `resources/templates/`."""

from collections import Counter
from dataclasses import dataclass, field
from datetime import date

from jinja2 import Environment, PackageLoader, StrictUndefined

from jira_gantt.gan.colors import LEGEND, BarStatus, bar_status, flag_note, risk_reasons
from jira_gantt.models.stream import StreamDefinition
from jira_gantt.services.plan import Plan
from jira_gantt.services.streams import VersionFiles
from jira_gantt.workdays import WorkCalendar

RED = (BarStatus.BLOCKED, BarStatus.LATE)
KIND_LABELS = {"epic": "Epics", "story": "Stories", "task": "Tasks", "subtask": "Sub-tasks"}


@dataclass(frozen=True)
class CreationSummary:
    stream_name: str
    slug: str
    version: str
    day: date
    perimeter: str
    start_date: date
    counts: dict[str, int]
    done: int
    total: int
    to_estimate: list[tuple[str, str]] = field(default_factory=list)
    dropped_links: list[tuple[str, str]] = field(default_factory=list)
    external_links: list[tuple[str, str]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    status_counts: dict[str, int] = field(default_factory=dict)
    attention: list[tuple[str, str, str]] = field(default_factory=list)  # red: (status, key, summary)
    at_risk: list[tuple[str, str, list[str]]] = field(default_factory=list)  # (key, summary, reasons)
    flagged: list[tuple[str, str, str]] = field(default_factory=list)  # (key, summary, flag note line)
    legend: tuple[tuple[str, str, str], ...] = LEGEND

    @property
    def problems(self) -> int:
        """What the tool could not honour: the links dropped to break a cycle."""
        return len(self.dropped_links)

    @classmethod
    def of(
        cls,
        definition: StreamDefinition,
        version: VersionFiles,
        plan: Plan,
        warnings: list[str],
        start_date: date,
        calendar: WorkCalendar,
    ) -> "CreationSummary":
        issues = [task.issue for task in plan.walk() if task.issue]
        by_key = {issue.key: issue for issue in issues}
        kinds = Counter(issue.kind.value for issue in issues)
        statuses = [(bar_status(t, by_key, version.day, calendar), t.issue) for t in plan.walk() if t.issue]
        status_counts = Counter(status for status, _ in statuses)
        return cls(
            stream_name=definition.name,
            slug=definition.slug,
            version=version.label,
            day=version.day,
            perimeter=definition.perimeter.describe(),
            start_date=start_date,
            counts={KIND_LABELS[kind]: kinds.get(kind, 0) for kind in KIND_LABELS},
            done=sum(1 for issue in issues if issue.is_done),
            total=len(issues),
            to_estimate=[(key, by_key[key].summary) for key in plan.report.to_estimate],
            dropped_links=[(link.before, link.after) for link in plan.report.dropped_links],
            external_links=plan.report.external_links,
            warnings=warnings,
            status_counts={status.value: status_counts[status] for status in BarStatus if status_counts[status]},
            attention=[
                (status.value, issue.key, issue.summary)
                for wanted in RED
                for status, issue in statuses
                if status is wanted
            ],
            flagged=[(issue.key, issue.summary, line) for issue in issues if (line := flag_note(issue))],
            at_risk=[
                (task.issue.key, task.issue.summary, reasons)
                for task in plan.walk()
                if task.issue and (reasons := risk_reasons(task, version.day, calendar))
            ],
        )


_ENV = Environment(
    loader=PackageLoader("jira_gantt", "resources/templates"),
    undefined=StrictUndefined,
    keep_trailing_newline=True,
    trim_blocks=True,
    lstrip_blocks=True,
    autoescape=False,  # noqa: S701 - renders Markdown, not HTML
)


def render_creation_report(summary: CreationSummary) -> str:
    return render_template("creation_report.md.j2", summary)


def render_template(name: str, summary: object) -> str:
    """Renders a report template of `resources/templates/`, with the summary available as `s`."""
    return _ENV.get_template(name).render(s=summary)
