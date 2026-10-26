"""The workflow of a stream: which Jira statuses mean "to do", "in progress", "ready", "released" and so on.

The Jira status category is not enough: in real workflows "Approved" and "Released" are both *done*, and some statuses
are even in the wrong category (e.g. "Working" as *done*). Each stream therefore has its own map of status names to
phases, in the `[workflow]` section of `stream.toml`. Names are compared case-insensitively and can be in any language.
Statuses missing from the map fall back to their Jira category.
"""

from pydantic import BaseModel, Field

from jira_gantt.models.jira import FALLBACK_PHASE as _FALLBACK
from jira_gantt.models.jira import Phase, StatusCategory

_EXPECTED_CATEGORY = {
    Phase.TO_DO: StatusCategory.NEW,
    Phase.IN_PROGRESS: StatusCategory.IN_PROGRESS,
    Phase.IN_REVIEW: StatusCategory.IN_PROGRESS,
    Phase.READY: StatusCategory.DONE,
    Phase.RELEASED: StatusCategory.DONE,
    Phase.DISCARDED: StatusCategory.DONE,
}


class Workflow(BaseModel):
    """Status names per phase. The defaults come from a real Jira Data Center workflow (English and Italian names)."""

    to_do: list[str] = Field(
        default_factory=lambda: [
            "Open", "Aperto", "To Do", "Backlog", "Da iniziare", "Da completare", "Selected for Development",
            "To Fix", "Reopened", "Riaperto",
        ]
    )  # fmt: skip
    in_progress: list[str] = Field(
        default_factory=lambda: ["In Progress", "In corso", "Analysis", "Sviluppo Completato", "Risolti", "Working"]
    )
    in_review: list[str] = Field(
        default_factory=lambda: ["Under Review", "In Review", "Da Testare", "In Testing", "Ready To Test", "UAT"]
    )
    ready: list[str] = Field(
        default_factory=lambda: ["Approved", "Tested", "Done", "Fatto", "Completed", "Chiuso", "Closed"]
    )
    released: list[str] = Field(default_factory=lambda: ["Released"])
    suspended: list[str] = Field(
        default_factory=lambda: [
            "Suspended", "UAT Suspended", "Internal Test Suspended", "StandBy", "Stand by", "Sospeso", "In Sospeso",
        ]
    )  # fmt: skip
    discarded: list[str] = Field(default_factory=lambda: ["Cancelled", "Rejected"])

    def _lookup(self) -> dict[str, Phase]:
        lookup: dict[str, Phase] = {}
        for phase in Phase:
            for name in getattr(self, phase.name.lower()):
                lookup.setdefault(name.strip().casefold(), phase)
        return lookup

    def mapped_phase(self, status: str) -> Phase | None:
        return self._lookup().get(status.strip().casefold())

    def phase_of(self, status: str, category: StatusCategory) -> Phase:
        """The phase of a status: from the map, otherwise from the Jira category."""
        return self.mapped_phase(status) or _FALLBACK[category]

    def check(self, status: str, category: StatusCategory) -> str | None:
        """A warning when a status is missing from the map or its Jira category contradicts the map."""
        phase = self.mapped_phase(status)
        if phase is None:
            fallback = _FALLBACK[category]
            return f"status '{status}' is not in the stream workflow: treated as '{fallback}' from its Jira category"
        expected = _EXPECTED_CATEGORY.get(phase)
        if expected is not None and expected is not category:
            return f"status '{status}' is in the Jira category '{category}' but the workflow maps it to '{phase}'"
        return None
