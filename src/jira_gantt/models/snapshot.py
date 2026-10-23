"""La fotografia di Jira usata per una versione del `.gan` (`<slug>-vNNN-AAAA-MM-GG.export.json`).

Non contiene mai il token. Serve all'import per sapere che cosa è cambiato nel `.gan` rispetto a Jira.
"""

from datetime import datetime

from pydantic import BaseModel

from jira_gantt.models.jira import JiraIssue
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
