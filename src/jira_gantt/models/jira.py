"""Jira issues, reduced to the data the `.gan` needs."""

import re
from datetime import date
from enum import StrEnum

from pydantic import BaseModel, Field

ISSUE_KEY = re.compile(r"^[A-Z][A-Z0-9_]+-\d+$")


class IssueKind(StrEnum):
    EPIC = "epic"
    STORY = "story"
    TASK = "task"
    SUBTASK = "subtask"


class StatusCategory(StrEnum):
    NEW = "new"
    IN_PROGRESS = "indeterminate"
    DONE = "done"


class JiraIssue(BaseModel):
    key: str
    kind: IssueKind
    type_name: str
    summary: str
    status: str
    status_category: StatusCategory
    priority: str | None = None
    assignee: str | None = None
    parent_key: str | None = Field(default=None, description="Parent story or task of a sub-task.")
    epic_key: str | None = Field(default=None, description="Epic of a story or a task.")
    due_date: date | None = None
    resolution_date: date | None = None
    original_estimate_s: int | None = None
    remaining_estimate_s: int | None = None
    time_spent_s: int | None = None
    story_points: float | None = None
    blocks: list[str] = Field(default_factory=list, description='Issues this one blocks ("blocks" link).')
    blocked_by: list[str] = Field(default_factory=list, description="Issues blocking this one.")
    started_at: date | None = Field(
        default=None, description='First transition to a status of the "In Progress" category, from the Jira history.'
    )

    @property
    def is_done(self) -> bool:
        return self.status_category is StatusCategory.DONE
