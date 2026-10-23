"""Fixture comuni: Portachiavi in memoria e un finto Jira Data Center (respx), senza rete né segreti reali."""

import json
import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

import httpx
import keyring
import pytest
import respx
from keyring.backend import KeyringBackend

from jira_gantt.clock import ROME
from jira_gantt.config import Settings
from jira_gantt.jira.mapping import FieldIds, first_start_date, in_progress_status_ids, to_issue
from jira_gantt.models.jira import JiraIssue

JIRA_URL = "http://jira.test:8080"
TOKEN = "segreto-di-prova-123"
EPIC_LINK = "customfield_10100"
STORY_POINTS = "customfield_10002"
NOW = datetime(2026, 10, 22, 10, 30, tzinfo=ROME)  # giovedì
STATUS_IDS = {"new": "1", "indeterminate": "3", "done": "6"}
STATUSES = [
    {"id": "1", "name": "Da fare", "statusCategory": {"key": "new"}},
    {"id": "3", "name": "In corso", "statusCategory": {"key": "indeterminate"}},
    {"id": "10001", "name": "In revisione", "statusCategory": {"key": "indeterminate"}},
    {"id": "6", "name": "Completato", "statusCategory": {"key": "done"}},
]


class MemoryKeyring(KeyringBackend):
    priority = 1  # type: ignore[assignment]

    def __init__(self) -> None:
        super().__init__()
        self.store: dict[tuple[str, str], str] = {}

    def get_password(self, service: str, username: str) -> str | None:
        return self.store.get((service, username))

    def set_password(self, service: str, username: str, password: str) -> None:
        self.store[(service, username)] = password

    def delete_password(self, service: str, username: str) -> None:
        if (service, username) not in self.store:
            raise keyring.errors.PasswordDeleteError("assente")
        del self.store[(service, username)]


@pytest.fixture(autouse=True)
def memory_keyring() -> Iterator[MemoryKeyring]:
    previous = keyring.get_keyring()
    backend = MemoryKeyring()
    keyring.set_keyring(backend)
    yield backend
    keyring.set_keyring(previous)


@pytest.fixture
def settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Settings:
    monkeypatch.setenv("JIRA_GANTT_JIRA_URL", JIRA_URL)
    monkeypatch.setenv("JIRA_GANTT_STREAMS_DIR", str(tmp_path / "streams"))
    monkeypatch.chdir(tmp_path)  # nessun .env del progetto
    return Settings()


def raw_issue(
    key: str,
    type_name: str,
    summary: str | None = None,
    *,
    category: str = "new",
    status: str | None = None,
    parent: str | None = None,
    epic: str | None = None,
    remaining_h: float | None = None,
    original_h: float | None = None,
    spent_h: float | None = None,
    resolved: str | None = None,
    assignee: str | None = None,
    priority: str = "Medium",
    blocks: list[str] | None = None,
    story_points: float | None = None,
    started: str | None = None,
) -> dict[str, Any]:
    """Una issue come la restituisce /rest/api/2/search di Jira Data Center.

    `started` aggiunge allo storico il passaggio a «In corso» in quella data (AAAA-MM-GG).
    """
    hours = 3600
    fields: dict[str, Any] = {
        "summary": summary or f"Titolo {key}",
        "issuetype": {"name": type_name, "subtask": type_name == "Sub-task"},
        "status": {
            "id": STATUS_IDS.get(category, "1"),
            "name": status
            or {"new": "Da fare", "indeterminate": "In corso", "done": "Completato"}.get(category, category),
            "statusCategory": {"key": category},
        },
        "priority": {"name": priority},
        "assignee": {"displayName": assignee} if assignee else None,
        "duedate": None,
        "resolutiondate": f"{resolved}T17:00:00.000+0200" if resolved else None,
        "timeoriginalestimate": int(original_h * hours) if original_h else None,
        "timeestimate": int(remaining_h * hours) if remaining_h else None,
        "timespent": int(spent_h * hours) if spent_h else None,
        "issuelinks": [
            {"type": {"name": "Blocks", "inward": "is blocked by", "outward": "blocks"}, "outwardIssue": {"key": k}}
            for k in blocks or []
        ],
        EPIC_LINK: epic,
        STORY_POINTS: story_points,
    }
    if parent:
        fields["parent"] = {"key": parent, "fields": {"issuetype": {"name": "Story", "subtask": False}}}
    histories: list[dict[str, Any]] = [
        {"created": "2026-09-01T10:00:00.000+0200", "items": [{"field": "assignee", "from": None, "to": "x"}]}
    ]
    if started:
        histories.append(
            {"created": f"{started}T09:00:00.000+0200", "items": [{"field": "status", "from": "1", "to": "3"}]}
        )
    if resolved:
        histories.append(
            {"created": f"{resolved}T17:00:00.000+0200", "items": [{"field": "status", "from": "3", "to": "6"}]}
        )
    return {"key": key, "fields": fields, "changelog": {"histories": histories}}


@dataclass
class FakeJira:
    """Risponde alle JQL che il progetto genera; le altre JQL vanno registrate in `queries`."""

    issues: list[dict[str, Any]] = field(default_factory=list)
    queries: dict[str, list[str]] = field(default_factory=dict)
    searches: list[str] = field(default_factory=list)
    changelog_searches: list[str] = field(default_factory=list)
    user: str = "Mario Rossi"

    def add(self, *issues: dict[str, Any]) -> None:
        self.issues.extend(issues)

    def by_key(self) -> dict[str, dict[str, Any]]:
        return {issue["key"]: issue for issue in self.issues}

    def run(self, jql: str) -> list[dict[str, Any]]:
        self.searches.append(jql)
        if jql in self.queries:
            return [self.by_key()[key] for key in self.queries[jql]]
        if match := re.fullmatch(r"key in \((.*)\)", jql):
            wanted = _keys(match[1])
            return [issue for issue in self.issues if issue["key"] in wanted]
        if match := re.fullmatch(r'"Epic Link" in \((.*)\) ORDER BY Rank ASC', jql):
            wanted = _keys(match[1])
            return [issue for issue in self.issues if issue["fields"].get(EPIC_LINK) in wanted]
        if match := re.fullmatch(r"parent in \((.*)\) ORDER BY Rank ASC", jql):
            wanted = _keys(match[1])
            return [issue for issue in self.issues if (issue["fields"].get("parent") or {}).get("key") in wanted]
        raise AssertionError(f"JQL non prevista dal finto Jira: {jql}")


def _keys(text: str) -> set[str]:
    return {key.strip() for key in text.split(",")}


@pytest.fixture
def fake_jira() -> Iterator[FakeJira]:
    jira = FakeJira()
    with respx.mock(base_url=JIRA_URL, assert_all_called=False) as router:

        def authorized(request: httpx.Request) -> bool:
            return request.headers.get("Authorization") == f"Bearer {TOKEN}"

        def myself(request: httpx.Request) -> httpx.Response:
            if not authorized(request):
                return httpx.Response(401)
            return httpx.Response(200, json={"displayName": jira.user})

        def fields(request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                json=[
                    {
                        "id": EPIC_LINK,
                        "name": "Epic Link",
                        "schema": {"custom": "com.pyxis.greenhopper.jira:gh-epic-link"},
                    },
                    {"id": STORY_POINTS, "name": "Story Points", "schema": {}},
                    {"id": "summary", "name": "Summary", "schema": {}},
                ],
            )

        def search(request: httpx.Request) -> httpx.Response:
            if not authorized(request):
                return httpx.Response(401)
            body = json.loads(request.content)
            if not isinstance(body.get("validateQuery", True), bool):  # come Data Center: nella POST solo booleano
                return httpx.Response(400, json={"errorMessages": ["Can not construct instance of java.lang.Boolean"]})
            found = jira.run(body["jql"])
            if "changelog" in body.get("expand", []):
                jira.changelog_searches.append(body["jql"])
            else:  # come Jira: lo storico solo se richiesto
                found = [{k: v for k, v in issue.items() if k != "changelog"} for issue in found]
            start, size = body["startAt"], body["maxResults"]
            return httpx.Response(200, json={"total": len(found), "issues": found[start : start + size]})

        router.get("/rest/api/2/myself").mock(side_effect=myself)
        router.get("/rest/api/2/field").mock(side_effect=fields)
        router.get("/rest/api/2/status").mock(return_value=httpx.Response(200, json=STATUSES))
        router.post("/rest/api/2/search").mock(side_effect=search)
        yield jira


@pytest.fixture
def with_token(memory_keyring: MemoryKeyring) -> None:
    memory_keyring.set_password("jira-gantt", JIRA_URL, TOKEN)


@pytest.fixture
def stream_example(fake_jira: FakeJira) -> FakeJira:
    """Uno stream tipico: un'epica con tre storie, sotto-task in corso e chiusi, una dipendenza, una storia senza
    stima."""
    fake_jira.add(
        raw_issue("FD-1", "Epic", "Firma digitale", category="indeterminate", started="2026-10-15"),
        raw_issue(
            "FD-2",
            "Story",
            "Firma del contratto",
            epic="FD-1",
            blocks=["FD-3"],
            assignee="Laura Bianchi",
            category="indeterminate",
            started="2026-10-15",
        ),
        raw_issue(
            "FD-21",
            "Sub-task",
            "Servizio di firma",
            parent="FD-2",
            remaining_h=16,
            assignee="Laura Bianchi",
            category="indeterminate",
            started="2026-10-15",
        ),
        raw_issue(
            "FD-22",
            "Sub-task",
            "Test di integrazione",
            parent="FD-2",
            category="done",
            spent_h=8,
            started="2026-10-19",
            resolved="2026-10-20",
        ),
        raw_issue("FD-3", "Story", "Archivio dei contratti firmati", epic="FD-1", original_h=24, priority="High"),
        raw_issue("FD-4", "Story", "Notifiche & avvisi <email>", epic="FD-1"),
    )
    return fake_jira


def mapped_issues(jira: FakeJira) -> dict[str, JiraIssue]:
    """Le issue del finto Jira come dopo la raccolta: mappate, con la data di passaggio a «In corso»."""
    ids = FieldIds(story_points=STORY_POINTS, epic_link=EPIC_LINK)
    in_progress = in_progress_status_ids(STATUSES)
    issues = {}
    for raw in jira.issues:
        issue = to_issue(raw, ids)
        issue.started_at = first_start_date(raw, in_progress)
        issues[issue.key] = issue
    return issues
