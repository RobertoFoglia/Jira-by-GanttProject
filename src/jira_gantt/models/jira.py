"""Jira issues, reduced to the data the `.gan` needs."""

import re
from datetime import date
from enum import StrEnum
from typing import Self

from pydantic import BaseModel, Field, model_validator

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


class Phase(StrEnum):
    """Where an issue is in its workflow; the stream workflow maps Jira status names to phases."""

    TO_DO = "to do"
    IN_PROGRESS = "in progress"
    IN_REVIEW = "in review"
    READY = "ready"
    RELEASED = "released"
    SUSPENDED = "suspended"
    DISCARDED = "discarded"


DONE_PHASES = frozenset({Phase.READY, Phase.RELEASED, Phase.DISCARDED})
STARTED_PHASES = frozenset({Phase.IN_PROGRESS, Phase.IN_REVIEW})
FALLBACK_PHASE = {
    StatusCategory.NEW: Phase.TO_DO,
    StatusCategory.IN_PROGRESS: Phase.IN_PROGRESS,
    StatusCategory.DONE: Phase.READY,
}


class JiraUser(BaseModel):
    """A person who can be assigned to the issues of a project: only the names, never e-mail or other data."""

    name: str = Field(description="Jira username.")
    display_name: str


class Suspension(BaseModel):
    """A period in a suspended status; `end` is None while the issue is still suspended."""

    start: date
    end: date | None = None


class JiraIssue(BaseModel):
    key: str
    kind: IssueKind
    type_name: str
    summary: str
    status: str
    status_category: StatusCategory
    priority: str | None = None
    assignee: str | None = Field(default=None, description="Display name, as shown in the Gantt resources.")
    assignee_username: str | None = Field(default=None, description="Jira username, used to assign on push.")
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
    phase: Phase | None = Field(default=None, description="From the stream workflow; by default from the category.")
    started_at: date | None = Field(default=None, description="First transition to an in-progress or in-review status.")
    review_since: date | None = Field(default=None, description="Start of the current review, if in review now.")
    ready_at: date | None = Field(default=None, description="First transition to a ready status (e.g. Approved).")
    released_at: date | None = Field(default=None, description="First transition to a released status.")
    suspensions: list[Suspension] = Field(default_factory=list, description="Periods in a suspended status.")
    flag: str | None = Field(default=None, description='Value of the "Flagged" field (e.g. "Impediment"), if flagged.')
    flagged_at: date | None = Field(default=None, description="When the flag was last set.")
    flag_comment: str | None = Field(default=None, description="The comment written with the flag, and only that one.")

    @model_validator(mode="after")
    def _default_phase(self) -> Self:
        if self.phase is None:
            self.phase = FALLBACK_PHASE[self.status_category]
        return self

    @property
    def current_phase(self) -> Phase:
        return self.phase or FALLBACK_PHASE[self.status_category]

    @property
    def is_done(self) -> bool:
        """Ready, released or discarded: the work on the issue is over."""
        return self.current_phase in DONE_PHASES

    @property
    def is_ready(self) -> bool:
        return self.current_phase in (Phase.READY, Phase.RELEASED)
