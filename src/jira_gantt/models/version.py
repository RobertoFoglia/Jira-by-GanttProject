"""What the application wrote in a version of the `.gan` (`<slug>-vNNN-YYYY-MM-DD.plan.json`).

Comparing the `.gan` (changed by hand in GanttProject) with this record, or with the state of the last push, tells
which planning changes have not been written to Jira yet.
"""

from datetime import date, datetime
from enum import StrEnum

from pydantic import BaseModel, Field


class Origin(StrEnum):
    CREATE = "create"
    PULL = "pull"
    ROLLBACK = "rollback"


class PlannedTask(BaseModel):
    start: date
    duration: int
    complete: int
    assignee: str | None = Field(default=None, description="Resource allocated in the Gantt (Jira display name).")


class VersionRecord(BaseModel):
    stream: str
    version: int
    origin: Origin
    created_at: datetime
    source_version: int | None = Field(default=None, description="The version a pull or a rollback started from.")
    tasks: dict[str, PlannedTask] = Field(default_factory=dict, description="Planning by Jira ID.")
    columns_added: list[str] = Field(
        default_factory=list,
        description="Columns the application added once to the task table (e.g. tpd13, Resources): never again.",
    )
    parents: dict[str, str | None] | None = Field(
        default=None,
        description="Nearest ancestor linked to Jira of every issue, as written; None in records older than it.",
    )


class PushRecord(BaseModel):
    """The planning written to Jira by a push (`push-YYYY-MM-DD-vNNN.json`)."""

    stream: str
    version: int
    pushed_at: datetime
    tasks: dict[str, PlannedTask] = Field(default_factory=dict)
