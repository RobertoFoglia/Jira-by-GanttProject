"""A stream definition: name, description and Jira perimeter (`streams/<slug>/stream.toml`).

Streams created before the English translation use Italian keys (`nome`, `perimetro`, `ticket`, ...): they are still
accepted when reading, and written back with the English names.
"""

import re
from datetime import date, datetime
from typing import Self

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, field_validator, model_validator

from jira_gantt.models.jira import ISSUE_KEY
from jira_gantt.models.workflow import Workflow

SLUG = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


class Perimeter(BaseModel):
    """What goes into the stream: a list of tickets or a JQL, never both."""

    tickets: list[str] = Field(default_factory=list, validation_alias=AliasChoices("tickets", "ticket"))
    jql: str | None = None

    @field_validator("tickets")
    @classmethod
    def _valid_keys(cls, keys: list[str]) -> list[str]:
        normalized = list(dict.fromkeys(key.strip().upper() for key in keys if key.strip()))
        invalid = [key for key in normalized if not ISSUE_KEY.match(key)]
        if invalid:
            raise ValueError(f"invalid Jira keys: {', '.join(invalid)}")
        return normalized

    @model_validator(mode="after")
    def _exactly_one(self) -> Self:
        if self.jql is not None and not self.jql.strip():
            self.jql = None
        if bool(self.tickets) == bool(self.jql):
            raise ValueError("give either a list of tickets or a JQL (exactly one of the two)")
        return self

    def describe(self) -> str:
        if self.jql:
            return f"JQL: {self.jql}"
        return "Tickets: " + ", ".join(self.tickets)


class StreamDefinition(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    slug: str
    name: str = Field(validation_alias=AliasChoices("name", "nome"))
    description: str = Field(default="", validation_alias=AliasChoices("description", "descrizione"))
    perimeter: Perimeter = Field(validation_alias=AliasChoices("perimeter", "perimetro"))
    start_date: date | None = Field(
        default=None,
        validation_alias=AliasChoices("start_date", "data_partenza"),
        description="When missing, tasks without dates start on the day of the run.",
    )
    created_at: datetime = Field(validation_alias=AliasChoices("created_at", "creato_il"))
    workflow: Workflow = Field(default_factory=Workflow, description="Jira status names per phase, for this stream.")

    @field_validator("slug")
    @classmethod
    def _valid_slug(cls, slug: str) -> str:
        if not SLUG.match(slug):
            raise ValueError(f"invalid slug: {slug!r} (lowercase letters, digits and hyphens)")
        return slug

    @field_validator("name")
    @classmethod
    def _name_not_blank(cls, name: str) -> str:
        if not name.strip():
            raise ValueError("the stream name is required")
        return name.strip()
