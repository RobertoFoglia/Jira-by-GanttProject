"""A stream definition: name, description and Jira perimeter (`streams/<slug>/stream.toml`).

Streams created before the English translation use Italian keys (`nome`, `perimetro`, `ticket`, ...): they are still
accepted when reading, and written back with the English names.
"""

import re
from datetime import date, datetime
from typing import Any, Self

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, field_validator, model_validator

from jira_gantt.models.jira import ISSUE_KEY
from jira_gantt.models.workflow import Workflow

SLUG = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


class Perimeter(BaseModel):
    """What goes into the stream: the union of some tickets and some JQL queries, minus the excluded issues.

    The older form (`ticket`/`tickets` or a single `jql`) is still accepted when reading.
    """

    tickets: list[str] = Field(default_factory=list)
    jqls: list[str] = Field(default_factory=list)
    exclude: list[str] = Field(default_factory=list, description="Left out even if a JQL or a ticket finds them.")

    @model_validator(mode="before")
    @classmethod
    def _older_form(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        data = dict(data)
        if "ticket" in data and "tickets" not in data:
            data["tickets"] = data.pop("ticket")
        if "jql" in data:
            jql = data.pop("jql")
            if jql:
                data["jqls"] = [*data.get("jqls", []), jql]
        return data

    @field_validator("tickets", "exclude")
    @classmethod
    def _valid_keys(cls, keys: list[str]) -> list[str]:
        return normalize_keys(keys)

    @field_validator("jqls")
    @classmethod
    def _clean_jqls(cls, jqls: list[str]) -> list[str]:
        return list(dict.fromkeys(jql.strip() for jql in jqls if jql.strip()))

    @model_validator(mode="after")
    def _not_empty(self) -> Self:
        if not self.tickets and not self.jqls:
            raise ValueError("give at least one ticket or one JQL")
        return self

    def describe(self) -> str:
        parts = []
        if self.tickets:
            parts.append("Tickets: " + ", ".join(self.tickets))
        parts.extend(f"JQL: {jql}" for jql in self.jqls)
        if self.exclude:
            parts.append("Excluded: " + ", ".join(self.exclude))
        return "; ".join(parts)


def normalize_keys(keys: list[str]) -> list[str]:
    """Upper-case, deduplicated Jira keys; invalid keys are an error."""
    normalized = list(dict.fromkeys(key.strip().upper() for key in keys if key.strip()))
    invalid = [key for key in normalized if not ISSUE_KEY.match(key)]
    if invalid:
        raise ValueError(f"invalid Jira keys: {', '.join(invalid)}")
    return normalized


class PerimeterChange(BaseModel):
    """One change of the perimeter, kept in `stream.toml` as history."""

    at: datetime
    change: str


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
    perimeter_history: list[PerimeterChange] = Field(default_factory=list)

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
