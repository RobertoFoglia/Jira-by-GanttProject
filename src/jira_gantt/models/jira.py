"""Le issue di Jira, ridotte ai soli dati che servono al `.gan`."""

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
    parent_key: str | None = Field(default=None, description="Storia o task padre di un sotto-task.")
    epic_key: str | None = Field(default=None, description="Epica di una storia o di un task.")
    due_date: date | None = None
    resolution_date: date | None = None
    original_estimate_s: int | None = None
    remaining_estimate_s: int | None = None
    time_spent_s: int | None = None
    story_points: float | None = None
    blocks: list[str] = Field(default_factory=list, description="Issue che questa blocca (link «blocks»).")
    blocked_by: list[str] = Field(default_factory=list, description="Issue che bloccano questa.")
    started_at: date | None = Field(
        default=None, description="Primo passaggio a uno stato di categoria «In corso», dallo storico di Jira."
    )

    @property
    def is_done(self) -> bool:
        return self.status_category is StatusCategory.DONE
