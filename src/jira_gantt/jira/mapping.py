"""From Jira REST responses to the domain models, keeping only the fields the `.gan` needs."""

from dataclasses import dataclass
from datetime import date
from typing import Any

from jira_gantt.models.jira import IssueKind, JiraIssue, StatusCategory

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


@dataclass(frozen=True)
class FieldIds:
    """Ids of the custom fields of this Jira instance."""

    story_points: str | None
    epic_link: str | None

    def requested(self) -> list[str]:
        return BASE_FIELDS + [f for f in (self.story_points, self.epic_link) if f]


def resolve_field_ids(fields: list[dict[str, Any]]) -> FieldIds:
    story_points = epic_link = None
    for field in fields:
        name = str(field.get("name", "")).strip().lower()
        custom = str((field.get("schema") or {}).get("custom", ""))
        if epic_link is None and (custom == _EPIC_LINK_SCHEMA or name == "epic link"):
            epic_link = str(field["id"])
        if story_points is None and name in {"story points", "story point", "story point estimate"}:
            story_points = str(field["id"])
    return FieldIds(story_points=story_points, epic_link=epic_link)


def to_issue(raw: dict[str, Any], ids: FieldIds) -> JiraIssue:
    fields: dict[str, Any] = raw.get("fields") or {}
    issuetype = fields.get("issuetype") or {}
    kind = _kind(issuetype)
    parent = fields.get("parent") or {}
    blocks, blocked_by = _blocking_links(fields.get("issuelinks") or [])
    status = fields.get("status") or {}
    return JiraIssue(
        key=str(raw["key"]),
        kind=kind,
        type_name=str(issuetype.get("name", "")),
        summary=str(fields.get("summary") or raw["key"]),
        status=str(status.get("name", "")),
        status_category=_status_category(status),
        priority=(fields.get("priority") or {}).get("name"),
        assignee=(fields.get("assignee") or {}).get("displayName"),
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


def _status_category(status: dict[str, Any]) -> StatusCategory:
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


def in_progress_status_ids(statuses: list[dict[str, Any]]) -> frozenset[str]:
    """Ids of the statuses in the "In Progress" category (indeterminate): the category counts, not the name."""
    return frozenset(
        str(status["id"])
        for status in statuses
        if (status.get("statusCategory") or {}).get("key") == StatusCategory.IN_PROGRESS.value
    )


def first_start_date(raw: dict[str, Any], in_progress_ids: frozenset[str]) -> date | None:
    """Date of the first transition to an "In Progress" status, from the history (`expand=changelog`)."""
    histories = (raw.get("changelog") or {}).get("histories") or []
    for history in sorted(histories, key=lambda h: str(h.get("created", ""))):
        for item in history.get("items") or []:
            if item.get("field") == "status" and str(item.get("to")) in in_progress_ids:
                return _date(history.get("created"))
    return None


def _date(value: Any) -> date | None:
    if not value:
        return None
    return date.fromisoformat(str(value)[:10])
