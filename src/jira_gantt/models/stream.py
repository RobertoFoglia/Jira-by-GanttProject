"""La definizione di uno stream: nome, descrizione e perimetro su Jira (`streams/<slug>/stream.toml`)."""

import re
from datetime import date, datetime
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from jira_gantt.models.jira import ISSUE_KEY

SLUG = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


class Perimeter(BaseModel):
    """Che cosa entra nello stream: una lista di ticket oppure una JQL, mai entrambe."""

    model_config = ConfigDict(populate_by_name=True)

    tickets: list[str] = Field(default_factory=list, alias="ticket")
    jql: str | None = None

    @field_validator("tickets")
    @classmethod
    def _valid_keys(cls, keys: list[str]) -> list[str]:
        normalized = list(dict.fromkeys(key.strip().upper() for key in keys if key.strip()))
        invalid = [key for key in normalized if not ISSUE_KEY.match(key)]
        if invalid:
            raise ValueError(f"chiavi Jira non valide: {', '.join(invalid)}")
        return normalized

    @model_validator(mode="after")
    def _exactly_one(self) -> Self:
        if self.jql is not None and not self.jql.strip():
            self.jql = None
        if bool(self.tickets) == bool(self.jql):
            raise ValueError("indicare una lista di ticket oppure una JQL (una sola delle due)")
        return self

    def describe(self) -> str:
        if self.jql:
            return f"JQL: {self.jql}"
        return "Ticket: " + ", ".join(self.tickets)


class StreamDefinition(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    slug: str
    name: str = Field(alias="nome")
    description: str = Field(default="", alias="descrizione")
    perimeter: Perimeter = Field(alias="perimetro")
    start_date: date | None = Field(
        default=None,
        alias="data_partenza",
        description="Se assente, i task senza date partono dal giorno dell'esecuzione.",
    )
    created_at: datetime = Field(alias="creato_il")

    @field_validator("slug")
    @classmethod
    def _valid_slug(cls, slug: str) -> str:
        if not SLUG.match(slug):
            raise ValueError(f"slug non valido: {slug!r} (minuscole, cifre e trattini)")
        return slug

    @field_validator("name")
    @classmethod
    def _name_not_blank(cls, name: str) -> str:
        if not name.strip():
            raise ValueError("il nome dello stream è obbligatorio")
        return name.strip()
