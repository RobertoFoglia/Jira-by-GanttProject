"""The Jira snapshot used for one version of the `.gan` (`<slug>-vNNN-YYYY-MM-DD.export.json`).

It never contains the token. The import uses it to find out what changed in the `.gan` compared to Jira.
"""

from datetime import datetime

from pydantic import BaseModel, Field

from jira_gantt.models.jira import JiraIssue, JiraUser
from jira_gantt.models.stream import Perimeter


class JiraSnapshot(BaseModel):
    stream: str
    version: int
    read_at: datetime
    jira_url: str
    perimeter: Perimeter
    story_points_field: str | None
    epic_link_field: str | None
    seed_keys: list[str]
    issues: list[JiraIssue]
    users: list[JiraUser] = Field(default_factory=list, description="People assignable in the projects of the stream.")
