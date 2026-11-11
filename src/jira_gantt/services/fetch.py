"""Collecting the issues of a stream from Jira.

The perimeter is the union of:
- tickets: every ticket with everything below it (epic → stories and tasks → sub-tasks);
- JQL queries: the results and their sub-tasks.
Then the missing ancestors are added (story of a sub-task, epic of a story), so the hierarchy in the Gantt is complete.
Excluded issues are left out with their sub-tasks; the stories of an excluded epic stay, without the epic.
Finally the people assignable in the projects of the issues are read, to become the resources of the Gantt.
"""

from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field

from jira_gantt.jira.client import JiraClient
from jira_gantt.jira.errors import JiraRequestError
from jira_gantt.jira.mapping import (
    FieldIds,
    FlagChange,
    apply_history,
    flag_comment,
    last_flag_added,
    resolve_field_ids,
    status_categories,
    status_transitions,
    to_issue,
)
from jira_gantt.models.jira import IssueKind, JiraIssue, JiraUser, StatusCategory
from jira_gantt.models.stream import Perimeter
from jira_gantt.models.workflow import Workflow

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
    users: list[JiraUser] = field(default_factory=list)
    expanded: set[str] = field(default_factory=set)  # issues whose children were read: epics, stories and tasks


def fetch_stream_issues(client: JiraClient, perimeter: Perimeter, workflow: Workflow | None = None) -> FetchResult:
    ids = resolve_field_ids(client.fields())
    collector = _Collector(client, ids, workflow or Workflow())

    excluded = set(perimeter.exclude)
    seeds: list[str] = []
    containers: list[str] = []
    expanded: set[str] = set()
    if perimeter.tickets:
        seeds += collector.add_by_template(JQL_BY_KEY, perimeter.tickets)
        missing = [key for key in perimeter.tickets if key not in collector.issues]
        if missing:
            raise JiraRequestError(f"tickets not found on Jira (or not visible with this token): {', '.join(missing)}")
        epics = [k for k in seeds if collector.issues[k].kind is IssueKind.EPIC]
        collector.add_epic_children(epics)
        expanded.update(epics)
        containers += [k for k, issue in collector.issues.items() if issue.kind in _CONTAINERS]
    for jql in perimeter.jqls:
        found = collector.add_jql(jql)
        seeds += [key for key in found if key not in seeds]
        containers += [k for k in found if collector.issues[k].kind in _CONTAINERS]
    parents = [k for k in containers if k not in excluded]
    collector.add_by_template(JQL_CHILDREN_BY_PARENT, parents)
    expanded.update(parents)

    collector.add_ancestors(excluded)
    collector.exclude(excluded)
    seeds = [key for key in seeds if key in collector.issues]
    collector.add_history(status_categories(client.statuses()))
    collector.add_flag_comments()
    collector.check_workflow()
    if ids.epic_link is None:
        collector.warnings.append('"Epic Link" field not found: the epic → story hierarchy uses the parent field')
    users = _project_users(client, collector.issues, collector.warnings)
    return FetchResult(collector.issues, seeds, ids, collector.warnings, users, expanded)


def lookup_issues(
    client: JiraClient, keys: Iterable[str], ids: FieldIds, workflow: Workflow | None = None
) -> dict[str, JiraIssue | None]:
    """Issues no longer in the perimeter, one key at a time: where they are now (an issue moved to another project
    answers to its old key with the new one), None if deleted or not visible."""
    fields = ["summary", "status", "issuetype", "parent", *([ids.epic_link] if ids.epic_link else [])]
    found: dict[str, JiraIssue | None] = {}
    for key in dict.fromkeys(keys):
        raw = client.search(JQL_BY_KEY.format(keys=key), fields, lenient=True)
        found[key] = to_issue(raw[0], ids, workflow) if raw else None
    return found


def _project_users(client: JiraClient, issues: dict[str, JiraIssue], warnings: list[str]) -> list[JiraUser]:
    """Active people assignable in the projects of the issues, one per display name (the name of a resource)."""
    by_display: dict[str, JiraUser] = {}
    for project in sorted({key.rsplit("-", 1)[0] for key in issues}):
        for user in client.project_users(project):
            if not user.get("active", True) or user.get("deleted") or not user.get("displayName"):
                continue
            person = JiraUser(name=str(user["name"]), display_name=str(user["displayName"]))
            known = by_display.setdefault(person.display_name, person)
            if known.name != person.name:
                warnings.append(f"two Jira users named '{person.display_name}': the Gantt resource is {known.name}")
    return sorted(by_display.values(), key=lambda user: user.display_name.casefold())


class _Collector:
    def __init__(self, client: JiraClient, ids: FieldIds, workflow: Workflow) -> None:
        self.client = client
        self.ids = ids
        self.workflow = workflow
        self.flag_changes: dict[str, FlagChange] = {}
        self.fields = ids.requested()
        self.issues: dict[str, JiraIssue] = {}
        self.warnings: list[str] = []

    def add_jql(self, jql: str, *, lenient: bool = False) -> list[str]:
        keys: list[str] = []
        for raw in self.client.search(jql, self.fields, lenient=lenient):
            issue = to_issue(raw, self.ids, self.workflow)
            self.issues.setdefault(issue.key, issue)
            keys.append(issue.key)
        return keys

    def add_by_template(self, template: str, keys: Iterable[str]) -> list[str]:
        """Searches in batches; by key in lenient mode, so a hidden key does not block the others."""
        lenient = template == JQL_BY_KEY
        found: list[str] = []
        for batch in _batches(list(dict.fromkeys(keys)), BATCH):
            found += self.add_jql(template.format(keys=", ".join(batch)), lenient=lenient)
        return found

    def add_epic_children(self, epics: list[str]) -> None:
        template = JQL_CHILDREN_BY_EPIC_LINK if self.ids.epic_link else JQL_CHILDREN_BY_PARENT
        self.add_by_template(template, epics)

    def add_history(self, categories: dict[str, StatusCategory]) -> None:
        """Dates from the status history (start, review, ready, released), for every issue: even a to-do issue may
        have been suspended or reopened."""
        for batch in _batches(list(self.issues), BATCH):
            jql = JQL_BY_KEY.format(keys=", ".join(batch))
            for raw in self.client.search(jql, ["status"], lenient=True, changelog=True):
                issue = self.issues.get(str(raw["key"]))
                if issue is not None:
                    apply_history(issue, status_transitions(raw), self.workflow, categories)
                    if issue.flag and (change := last_flag_added(raw)) is not None:
                        issue.flagged_at = change.at.date()
                        self.flag_changes[issue.key] = change

    def add_flag_comments(self) -> None:
        """The comment written with the flag, for open flagged issues only; other comments are ignored."""
        open_flagged = [k for k, i in self.issues.items() if i.flag and not i.is_done and k in self.flag_changes]
        for batch in _batches(open_flagged, BATCH):
            for raw in self.client.search(JQL_BY_KEY.format(keys=", ".join(batch)), ["comment"], lenient=True):
                key = str(raw["key"])
                comments = ((raw.get("fields") or {}).get("comment") or {}).get("comments") or []
                if key in self.issues:
                    self.issues[key].flag_comment = flag_comment(comments, self.flag_changes[key])
        stale = sorted(k for k, i in self.issues.items() if i.flag and i.is_done)
        if stale:
            self.warnings.append(f"flag still set on closed issues (ignored): {', '.join(stale)}")

    def check_workflow(self) -> None:
        """Warns once per status that is missing from the workflow or contradicts its Jira category."""
        seen: dict[str, str | None] = {}
        for issue in self.issues.values():
            if issue.status not in seen:
                seen[issue.status] = self.workflow.check(issue.status, issue.status_category)
        self.warnings.extend(warning for warning in seen.values() if warning)

    def add_ancestors(self, excluded: set[str]) -> None:
        while wanted := self._missing_ancestors() - excluded:  # an excluded ancestor is never fetched
            self.add_by_template(JQL_BY_KEY, sorted(wanted))
            unresolved = wanted - self.issues.keys()
            if unresolved:  # deleted, or not visible with this token
                self.warnings.append(f"ancestors not readable on Jira: {', '.join(sorted(unresolved))}")
                self._detach(unresolved)

    def _missing_ancestors(self) -> set[str]:
        return {
            key
            for issue in self.issues.values()
            for key in (issue.parent_key, issue.epic_key)
            if key and key not in self.issues
        }

    def exclude(self, excluded: set[str]) -> None:
        """Drops the excluded issues and their sub-tasks; issues of an excluded epic stay, without the epic."""
        gone = {key for key, issue in self.issues.items() if key in excluded or issue.parent_key in excluded}
        for key in gone:
            del self.issues[key]
        self._detach(excluded)

    def _detach(self, unresolved: set[str]) -> None:
        for issue in self.issues.values():
            if issue.parent_key in unresolved:
                issue.parent_key = None
            if issue.epic_key in unresolved:
                issue.epic_key = None


def _batches(items: list[str], size: int) -> Iterator[list[str]]:
    for start in range(0, len(items), size):
        yield items[start : start + size]
