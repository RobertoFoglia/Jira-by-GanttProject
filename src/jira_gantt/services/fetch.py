"""Raccolta da Jira delle issue di uno stream.

- Lista di ticket: ogni ticket con tutto ciò che sta sotto (epica → storie e task → sotto-task).
- JQL: i risultati e i loro sotto-task.
In entrambi i casi si aggiungono gli antenati mancanti (storia di un sotto-task, epica di una storia), così la
gerarchia nel Gantt è completa.
"""

from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field

from jira_gantt.jira.client import JiraClient
from jira_gantt.jira.errors import JiraRequestError
from jira_gantt.jira.mapping import (
    FieldIds,
    first_start_date,
    in_progress_status_ids,
    resolve_field_ids,
    to_issue,
)
from jira_gantt.models.jira import IssueKind, JiraIssue, StatusCategory
from jira_gantt.models.stream import Perimeter

BATCH = 50
JQL_BY_KEY = "key in ({keys})"
JQL_CHILDREN_BY_PARENT = "parent in ({keys}) ORDER BY Rank ASC"
JQL_CHILDREN_BY_EPIC_LINK = '"Epic Link" in ({keys}) ORDER BY Rank ASC'
_CONTAINERS = (IssueKind.STORY, IssueKind.TASK)


@dataclass
class FetchResult:
    issues: dict[str, JiraIssue]
    seed_keys: list[str]
    field_ids: FieldIds
    warnings: list[str] = field(default_factory=list)


def fetch_stream_issues(client: JiraClient, perimeter: Perimeter) -> FetchResult:
    ids = resolve_field_ids(client.fields())
    collector = _Collector(client, ids)

    if perimeter.tickets:
        seeds = collector.add_by_template(JQL_BY_KEY, perimeter.tickets)
        missing = [key for key in perimeter.tickets if key not in collector.issues]
        if missing:
            raise JiraRequestError(f"ticket non trovati su Jira (o non visibili col token): {', '.join(missing)}")
        collector.add_epic_children([k for k in seeds if collector.issues[k].kind is IssueKind.EPIC])
        containers = [k for k, issue in collector.issues.items() if issue.kind in _CONTAINERS]
    else:
        seeds = collector.add_jql(perimeter.jql or "")  # Perimeter garantisce una JQL se non ci sono ticket
        containers = [k for k in seeds if collector.issues[k].kind in _CONTAINERS]
    collector.add_by_template(JQL_CHILDREN_BY_PARENT, containers)

    collector.add_ancestors()
    collector.add_start_dates(in_progress_status_ids(client.statuses()))
    if ids.epic_link is None:
        collector.warnings.append("campo «Epic Link» non trovato: la gerarchia epica → storie usa il campo parent")
    return FetchResult(collector.issues, seeds, ids, collector.warnings)


class _Collector:
    def __init__(self, client: JiraClient, ids: FieldIds) -> None:
        self.client = client
        self.ids = ids
        self.fields = ids.requested()
        self.issues: dict[str, JiraIssue] = {}
        self.warnings: list[str] = []

    def add_jql(self, jql: str, *, lenient: bool = False) -> list[str]:
        keys: list[str] = []
        for raw in self.client.search(jql, self.fields, lenient=lenient):
            issue = to_issue(raw, self.ids)
            self.issues.setdefault(issue.key, issue)
            keys.append(issue.key)
        return keys

    def add_by_template(self, template: str, keys: Iterable[str]) -> list[str]:
        """Cerca a lotti; per chiave in modalità tollerante, così una chiave invisibile non blocca le altre."""
        lenient = template == JQL_BY_KEY
        found: list[str] = []
        for batch in _batches(list(dict.fromkeys(keys)), BATCH):
            found += self.add_jql(template.format(keys=", ".join(batch)), lenient=lenient)
        return found

    def add_epic_children(self, epics: list[str]) -> None:
        template = JQL_CHILDREN_BY_EPIC_LINK if self.ids.epic_link else JQL_CHILDREN_BY_PARENT
        self.add_by_template(template, epics)

    def add_start_dates(self, in_progress_ids: frozenset[str]) -> None:
        """Data del primo passaggio a «In corso», solo per le issue già iniziate o chiuse."""
        started = [k for k, issue in self.issues.items() if issue.status_category is not StatusCategory.NEW]
        for batch in _batches(started, BATCH):
            jql = JQL_BY_KEY.format(keys=", ".join(batch))
            for raw in self.client.search(jql, ["status"], lenient=True, changelog=True):
                issue = self.issues.get(str(raw["key"]))
                if issue is not None:
                    issue.started_at = first_start_date(raw, in_progress_ids)

    def add_ancestors(self) -> None:
        while wanted := self._missing_ancestors():
            self.add_by_template(JQL_BY_KEY, sorted(wanted))
            unresolved = wanted - self.issues.keys()
            if unresolved:  # cancellati, o non visibili con questo token
                self.warnings.append(f"antenati non leggibili su Jira: {', '.join(sorted(unresolved))}")
                self._detach(unresolved)

    def _missing_ancestors(self) -> set[str]:
        return {
            key
            for issue in self.issues.values()
            for key in (issue.parent_key, issue.epic_key)
            if key and key not in self.issues
        }

    def _detach(self, unresolved: set[str]) -> None:
        for issue in self.issues.values():
            if issue.parent_key in unresolved:
                issue.parent_key = None
            if issue.epic_key in unresolved:
                issue.epic_key = None


def _batches(items: list[str], size: int) -> Iterator[list[str]]:
    for start in range(0, len(items), size):
        yield items[start : start + size]
