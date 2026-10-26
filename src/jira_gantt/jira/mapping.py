"""From Jira REST responses to the domain models, keeping only the fields the `.gan` needs."""

from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from jira_gantt.models.jira import STARTED_PHASES, IssueKind, JiraIssue, Phase, StatusCategory, Suspension
from jira_gantt.models.workflow import Workflow

BASE_FIELDS = [
    "summary",
    "status",
    "issuetype",
    "priority",
    "parent",
    "subtasks",
    "issuelinks",
    "assignee",
    "duedate",
    "resolutiondate",
    "timeoriginalestimate",
    "timeestimate",
    "timespent",
]

_EPIC_TYPES = {"epic", "epica"}  # Jira instances in Italian name the types "Epica" and "Storia"
_STORY_TYPES = {"story", "storia", "user story"}
_EPIC_LINK_SCHEMA = "com.pyxis.greenhopper.jira:gh-epic-link"
_FLAGGED_NAMES = {"flagged", "contrassegnato"}  # the Agile "Flagged" field, in any language
_TARGET_START_SCHEMA = "com.atlassian.jpo:jpo-custom-field-baseline-start"  # Advanced Roadmaps
_TARGET_END_SCHEMA = "com.atlassian.jpo:jpo-custom-field-baseline-end"
_START_DATE_NAMES = {"start date", "data di inizio", "data inizio"}
_FLAG_MARKER = "(flag)"  # Jira starts the comment written with a flag with "(flag) Flag added"
_FLAG_COMMENT_WINDOW_S = 120


@dataclass(frozen=True)
class FieldIds:
    """Ids of the custom fields of this Jira instance."""

    story_points: str | None
    epic_link: str | None
    flagged: str | None = None
    target_start: str | None = None
    target_end: str | None = None
    start_date: str | None = None

    def requested(self) -> list[str]:
        return BASE_FIELDS + [f for f in (self.story_points, self.epic_link, self.flagged) if f]


def resolve_field_ids(fields: list[dict[str, Any]]) -> FieldIds:
    story_points = epic_link = flagged = target_start = target_end = start_date = None
    for field in fields:
        name = str(field.get("name", "")).strip().lower()
        custom = str((field.get("schema") or {}).get("custom", ""))
        if epic_link is None and (custom == _EPIC_LINK_SCHEMA or name == "epic link"):
            epic_link = str(field["id"])
        if story_points is None and name in {"story points", "story point", "story point estimate"}:
            story_points = str(field["id"])
        if flagged is None and name in _FLAGGED_NAMES:
            flagged = str(field["id"])
        if target_start is None and (custom == _TARGET_START_SCHEMA or name == "target start"):
            target_start = str(field["id"])
        if target_end is None and (custom == _TARGET_END_SCHEMA or name == "target end"):
            target_end = str(field["id"])
        if start_date is None and name in _START_DATE_NAMES:
            start_date = str(field["id"])
    return FieldIds(
        story_points=story_points,
        epic_link=epic_link,
        flagged=flagged,
        target_start=target_start,
        target_end=target_end,
        start_date=start_date,
    )


def to_issue(raw: dict[str, Any], ids: FieldIds, workflow: Workflow | None = None) -> JiraIssue:
    fields: dict[str, Any] = raw.get("fields") or {}
    issuetype = fields.get("issuetype") or {}
    kind = _kind(issuetype)
    parent = fields.get("parent") or {}
    blocks, blocked_by = _blocking_links(fields.get("issuelinks") or [])
    status = fields.get("status") or {}
    category = status_category(status)
    return JiraIssue(
        key=str(raw["key"]),
        kind=kind,
        type_name=str(issuetype.get("name", "")),
        summary=str(fields.get("summary") or raw["key"]),
        status=str(status.get("name", "")),
        status_category=category,
        phase=(workflow or Workflow()).phase_of(str(status.get("name", "")), category),
        priority=(fields.get("priority") or {}).get("name"),
        assignee=(fields.get("assignee") or {}).get("displayName"),
        assignee_username=(fields.get("assignee") or {}).get("name"),
        parent_key=parent.get("key") if kind is IssueKind.SUBTASK else None,
        epic_key=_epic_key(fields, kind, ids),
        due_date=_date(fields.get("duedate")),
        resolution_date=_date(fields.get("resolutiondate")),
        original_estimate_s=fields.get("timeoriginalestimate"),
        remaining_estimate_s=fields.get("timeestimate"),
        time_spent_s=fields.get("timespent"),
        story_points=fields.get(ids.story_points) if ids.story_points else None,
        blocks=blocks,
        blocked_by=blocked_by,
        flag=_flag(fields.get(ids.flagged)) if ids.flagged else None,
    )


def _kind(issuetype: dict[str, Any]) -> IssueKind:
    name = str(issuetype.get("name", "")).strip().lower()
    if issuetype.get("subtask"):
        return IssueKind.SUBTASK
    if name in _EPIC_TYPES:
        return IssueKind.EPIC
    if name in _STORY_TYPES:
        return IssueKind.STORY
    return IssueKind.TASK


def _flag(value: Any) -> str | None:
    """The values of the "Flagged" multi-checkbox (e.g. "Impediment"), or None when not flagged."""
    if not value:
        return None
    options = value if isinstance(value, list) else [value]
    names = [str(o.get("value", "")) if isinstance(o, dict) else str(o) for o in options]
    return ", ".join(n for n in names if n) or None


def status_category(status: dict[str, Any]) -> StatusCategory:
    """The category of a Jira status; unknown ones (e.g. "undefined") count as new."""
    key = str((status.get("statusCategory") or {}).get("key", "new"))
    try:
        return StatusCategory(key)
    except ValueError:
        return StatusCategory.NEW


def _blocking_links(links: list[dict[str, Any]]) -> tuple[list[str], list[str]]:
    blocks: list[str] = []
    blocked_by: list[str] = []
    for link in links:
        link_type = link.get("type") or {}
        if str(link_type.get("name", "")).lower() != "blocks" and str(link_type.get("outward", "")).lower() != "blocks":
            continue
        if "outwardIssue" in link:
            blocks.append(str(link["outwardIssue"]["key"]))
        elif "inwardIssue" in link:
            blocked_by.append(str(link["inwardIssue"]["key"]))
    return blocks, blocked_by


def _epic_key(fields: dict[str, Any], kind: IssueKind, ids: FieldIds) -> str | None:
    """The epic of a story or task: from the "Epic Link" field (Data Center) or from an epic parent (Cloud)."""
    if kind in (IssueKind.EPIC, IssueKind.SUBTASK):
        return None
    if ids.epic_link and fields.get(ids.epic_link):
        return str(fields[ids.epic_link])
    parent = fields.get("parent") or {}
    if _kind((parent.get("fields") or {}).get("issuetype") or {}) is IssueKind.EPIC:
        return str(parent["key"])
    return None


def status_categories(statuses: list[dict[str, Any]]) -> dict[str, StatusCategory]:
    """Status id → Jira category, from `GET /status`."""
    return {str(status["id"]): status_category(status) for status in statuses if status.get("id") is not None}


@dataclass(frozen=True)
class Transition:
    day: date
    status: str
    status_id: str


def status_transitions(raw: dict[str, Any]) -> list[Transition]:
    """The status changes of an issue, oldest first, from the history (`expand=changelog`)."""
    found: list[tuple[str, Transition]] = []
    for history in (raw.get("changelog") or {}).get("histories") or []:
        created = str(history.get("created", ""))
        day = _date(created)
        if day is None:
            continue
        for item in history.get("items") or []:
            if item.get("field") == "status":
                found.append((created, Transition(day, str(item.get("toString") or ""), str(item.get("to") or ""))))
    return [transition for _, transition in sorted(found, key=lambda pair: pair[0])]


def apply_history(
    issue: JiraIssue, transitions: list[Transition], workflow: Workflow, categories: dict[str, StatusCategory]
) -> None:
    """Dates from the status history, by phase of the stream workflow (names in any language)."""

    def phase(transition: Transition) -> Phase:
        return workflow.phase_of(transition.status, categories.get(transition.status_id, StatusCategory.NEW))

    phases = [(transition.day, phase(transition)) for transition in transitions]
    issue.started_at = next((day for day, p in phases if p in STARTED_PHASES), None)
    issue.ready_at = next((day for day, p in phases if p is Phase.READY), None)
    issue.released_at = next((day for day, p in phases if p is Phase.RELEASED), None)
    issue.suspensions = _suspensions(phases)
    issue.review_since = None
    if issue.current_phase is Phase.IN_REVIEW:
        issue.review_since = next((day for day, p in reversed(phases) if p is Phase.IN_REVIEW), None)


def _suspensions(phases: list[tuple[date, Phase]]) -> list[Suspension]:
    """Periods in a suspended status: from entering it to the first transition to another phase."""
    periods: list[Suspension] = []
    current: date | None = None
    for day, phase in phases:
        if phase is Phase.SUSPENDED and current is None:
            current = day
        elif phase is not Phase.SUSPENDED and current is not None:
            periods.append(Suspension(start=current, end=day))
            current = None
    if current is not None:
        periods.append(Suspension(start=current))
    return periods


@dataclass(frozen=True)
class FlagChange:
    at: datetime
    author: str


def last_flag_added(raw: dict[str, Any]) -> FlagChange | None:
    """When (and by whom) the "Flagged" field was last set, from the history."""
    found: FlagChange | None = None
    for history in (raw.get("changelog") or {}).get("histories") or []:
        for item in history.get("items") or []:
            if str(item.get("field", "")).lower() in _FLAGGED_NAMES and item.get("toString"):
                at = _datetime(history.get("created"))
                if at is not None and (found is None or at > found.at):
                    found = FlagChange(at, _author(history.get("author")))
    return found


def flag_comment(comments: list[dict[str, Any]], change: FlagChange) -> str | None:
    """The comment written together with the flag: same author, within two minutes; Jira's "(flag)" line removed.

    Only this comment is used: the others are never read into the `.gan` or saved.
    """
    for comment in comments:
        at = _datetime(comment.get("created"))
        if at is None or _author(comment.get("author")) != change.author:
            continue
        if abs((at - change.at).total_seconds()) > _FLAG_COMMENT_WINDOW_S:
            continue
        lines = str(comment.get("body") or "").strip().splitlines()
        if lines and lines[0].strip().lower().startswith(_FLAG_MARKER):
            lines = lines[1:]
        text = " ".join(line.strip() for line in lines if line.strip())
        return text or None
    return None


def _author(author: Any) -> str:
    if not isinstance(author, dict):
        return ""
    return str(author.get("name") or author.get("key") or author.get("displayName") or "")


def _datetime(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.strptime(str(value), "%Y-%m-%dT%H:%M:%S.%f%z")
    except ValueError:
        return None


def _date(value: Any) -> date | None:
    if not value:
        return None
    return date.fromisoformat(str(value)[:10])
