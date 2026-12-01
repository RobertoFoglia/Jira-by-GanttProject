"""Shared fixtures: in-memory Keychain and a fake Jira Data Center (respx), with no network and no real secrets."""

import json
import re
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

import httpx
import keyring
import pytest
import respx
from keyring.backend import KeyringBackend

from jira_gantt.clock import ROME
from jira_gantt.config import Settings
from jira_gantt.jira.mapping import (
    FieldIds,
    apply_history,
    flag_comment,
    last_flag_added,
    status_categories,
    status_transitions,
    to_issue,
)
from jira_gantt.models.jira import JiraIssue
from jira_gantt.models.workflow import Workflow

if TYPE_CHECKING:
    from jira_gantt.jira.client import JiraClient
    from jira_gantt.services.streams import StreamStore

JIRA_URL = "http://jira.test:8080"
TOKEN = "test-secret-123"
EPIC_LINK = "customfield_10100"
STORY_POINTS = "customfield_10002"
FLAGGED = "customfield_10200"
TARGET_START = "customfield_10401"
TARGET_END = "customfield_10402"
START_DATE = "customfield_10804"
NOW = datetime(2026, 10, 22, 10, 30, tzinfo=ROME)  # Thursday
STATUS_IDS = {"new": "1", "indeterminate": "3", "done": "6"}
# Statuses of a real Data Center workflow, with its quirks: "Approved" and "Released" are both done, "Working" is done
# by mistake, "Suspended" is new
STATUSES = [
    {"id": "1", "name": "To Do", "statusCategory": {"key": "new"}},
    {"id": "3", "name": "In Progress", "statusCategory": {"key": "indeterminate"}},
    {"id": "10001", "name": "In Review", "statusCategory": {"key": "indeterminate"}},
    {"id": "10002", "name": "Under Review", "statusCategory": {"key": "indeterminate"}},
    {"id": "6", "name": "Done", "statusCategory": {"key": "done"}},
    {"id": "10003", "name": "Approved", "statusCategory": {"key": "done"}},
    {"id": "10004", "name": "Released", "statusCategory": {"key": "done"}},
    {"id": "10005", "name": "Working", "statusCategory": {"key": "done"}},
    {"id": "10006", "name": "Suspended", "statusCategory": {"key": "new"}},
    {"id": "10007", "name": "Cancelled", "statusCategory": {"key": "done"}},
]
STATUS_BY_NAME = {status["name"]: status for status in STATUSES}
USERS = {"Laura Bianchi": "lbianchi", "Anna Verdi": "averdi", "Mario Rossi": "mrossi", "Mario Rossini": "mrossini"}


def _symlinks_supported() -> bool:
    """Whether this system lets the tests create symbolic links (Windows: only with Developer Mode or as admin)."""
    with tempfile.TemporaryDirectory() as folder:
        try:
            (Path(folder) / "link").symlink_to("target")
        except OSError:
            return False
    return True


requires_symlinks = pytest.mark.skipif(not _symlinks_supported(), reason="symbolic links not available here")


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
            raise keyring.errors.PasswordDeleteError("missing")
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
    monkeypatch.chdir(tmp_path)  # no project .env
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
    history: list[tuple[str, str]] | None = None,
    flag: str | None = None,
    flag_at: str = "2026-10-20",
    flag_comment: str | None = None,
) -> dict[str, Any]:
    """An issue as /rest/api/2/search of Jira Data Center returns it.

    `started` adds to the history the transition to "In Progress" on that date (YYYY-MM-DD), `resolved` the
    transition to "Done"; `history` adds any other (date, status name) transition. A `status` from `STATUSES` brings
    its own id and category.
    """
    known = STATUS_BY_NAME.get(status or "")
    if known is not None:
        category = known["statusCategory"]["key"]
    hours = 3600
    fields: dict[str, Any] = {
        "summary": summary or f"Summary {key}",
        "issuetype": {"name": type_name, "subtask": type_name == "Sub-task"},
        "status": {
            "id": known["id"] if known else STATUS_IDS.get(category, "1"),
            "name": status or {"new": "To Do", "indeterminate": "In Progress", "done": "Done"}.get(category, category),
            "statusCategory": {"key": category},
        },
        "priority": {"name": priority},
        "assignee": {"displayName": assignee, "name": USERS.get(assignee, "unknown")} if assignee else None,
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
        FLAGGED: [{"value": flag, "id": "10100"}] if flag else None,
    }
    if parent:
        fields["parent"] = {"key": parent, "fields": {"issuetype": {"name": "Story", "subtask": False}}}
    histories: list[dict[str, Any]] = [
        {"created": "2026-09-01T10:00:00.000+0200", "items": [{"field": "assignee", "from": None, "to": "x"}]}
    ]
    transitions = list(history or [])
    if started:
        transitions.append((started, "In Progress"))
    if resolved and not any(day == resolved for day, _ in transitions):
        transitions.append((resolved, "Done"))
    for day, name in transitions:
        target = STATUS_BY_NAME[name]
        item = {"field": "status", "from": "1", "to": target["id"], "toString": name}
        hour = "17" if name in ("Done", "Approved", "Released") else "09"
        histories.append({"created": f"{day}T{hour}:00:00.000+0200", "items": [item]})
    if flag:
        histories.append(
            {
                "created": f"{flag_at}T10:00:00.000+0200",
                "author": {"name": "lbianchi"},
                "items": [{"field": "Flagged", "fromString": None, "toString": flag}],
            }
        )
        fields["comment"] = {
            "comments": [
                {"author": {"name": "mrossi"}, "created": f"{flag_at}T10:00:10.000+0200", "body": "unrelated"},
                {
                    "author": {"name": "lbianchi"},
                    "created": f"{flag_at}T10:00:05.000+0200",
                    "body": f"(flag) Flag added\n\n{flag_comment}" if flag_comment else "(flag) Flag added",
                },
            ]
        }
    return {"key": key, "fields": fields, "changelog": {"histories": histories}}


@dataclass
class FakeJira:
    """Answers the JQL the project generates; any other JQL must be registered in `queries`."""

    issues: list[dict[str, Any]] = field(default_factory=list)
    queries: dict[str, list[str]] = field(default_factory=dict)
    searches: list[str] = field(default_factory=list)
    changelog_searches: list[str] = field(default_factory=list)
    comment_searches: list[str] = field(default_factory=list)
    writes: list[tuple[str, dict[str, Any]]] = field(default_factory=list)
    project_user_searches: list[str] = field(default_factory=list)
    rejected_writes: set[str] = field(default_factory=set)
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
        raise AssertionError(f"JQL not expected by the fake Jira: {jql}")


def _keys(text: str) -> set[str]:
    return {key.strip() for key in text.split(",")}


@contextmanager
def fake_jira_server() -> Iterator[FakeJira]:
    """The fake Jira on JIRA_URL while the block lasts (the tests, and the demo of `scripts/screenshots.py`)."""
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
                    {
                        "id": TARGET_START,
                        "name": "Target start",
                        "schema": {"custom": "com.atlassian.jpo:jpo-custom-field-baseline-start"},
                    },
                    {
                        "id": TARGET_END,
                        "name": "Target end",
                        "schema": {"custom": "com.atlassian.jpo:jpo-custom-field-baseline-end"},
                    },
                    {"id": START_DATE, "name": "Start Date", "schema": {"type": "date"}},
                    {"id": "customfield_10806", "name": "Test Start Date", "schema": {"type": "date"}},
                    {
                        "id": FLAGGED,
                        "name": "Flagged",
                        "schema": {"custom": "com.atlassian.jira.plugin.system.customfieldtypes:multicheckboxes"},
                    },
                    {"id": "summary", "name": "Summary", "schema": {}},
                ],
            )

        def search(request: httpx.Request) -> httpx.Response:
            if not authorized(request):
                return httpx.Response(401)
            body = json.loads(request.content)
            if not isinstance(body.get("validateQuery", True), bool):  # like Data Center: only a boolean in the POST
                return httpx.Response(400, json={"errorMessages": ["Can not construct instance of java.lang.Boolean"]})
            found = jira.run(body["jql"])
            if "comment" in body.get("fields", []):
                jira.comment_searches.append(body["jql"])
            if "changelog" in body.get("expand", []):
                jira.changelog_searches.append(body["jql"])
            else:  # like Jira: the history only when requested
                found = [{k: v for k, v in issue.items() if k != "changelog"} for issue in found]
            start, size = body["startAt"], body["maxResults"]
            return httpx.Response(200, json={"total": len(found), "issues": found[start : start + size]})

        router.get("/rest/api/2/myself").mock(side_effect=myself)
        router.get("/rest/api/2/field").mock(side_effect=fields)
        router.get("/rest/api/2/status").mock(return_value=httpx.Response(200, json=STATUSES))
        router.post("/rest/api/2/search").mock(side_effect=search)

        def update(request: httpx.Request, key: str) -> httpx.Response:
            if not authorized(request):
                return httpx.Response(401)
            if key in jira.rejected_writes:
                return httpx.Response(400, json={"errorMessages": [], "errors": {"duedate": "not on the screen"}})
            body = json.loads(request.content)
            jira.writes.append((key, body))
            fields = jira.by_key()[key]["fields"]
            for name, value in body["fields"].items():
                if name == "assignee":
                    display = next(d for d, u in USERS.items() if u == value["name"])
                    fields["assignee"] = {"name": value["name"], "displayName": display}
                elif name == "timetracking":
                    if "remainingEstimate" in value:
                        fields["timeestimate"] = int(value["remainingEstimate"].removesuffix("h")) * 3600
                    if "originalEstimate" in value:
                        fields["timeoriginalestimate"] = int(value["originalEstimate"].removesuffix("h")) * 3600
                else:
                    fields[name] = value
            return httpx.Response(204)

        def assignable(request: httpx.Request) -> httpx.Response:
            if "project" in request.url.params:  # everyone assignable in the project, an inactive user too
                start = int(request.url.params.get("startAt", "0"))
                people = [{"name": u, "displayName": d, "active": True} for d, u in USERS.items()]
                people.append({"name": "former", "displayName": "Former Colleague", "active": False})
                jira.project_user_searches.append(request.url.params["project"])
                return httpx.Response(200, json=people[start:])
            query = request.url.params["username"].casefold()
            found = [{"name": u, "displayName": d} for d, u in USERS.items() if query in d.casefold() or query in u]
            return httpx.Response(200, json=found)

        router.get("/rest/api/2/user/assignable/search").mock(side_effect=assignable)
        router.put(url__regex=r"/rest/api/2/issue/(?P<key>[A-Z][A-Z0-9_]+-\d+)$").mock(side_effect=update)
        yield jira


@pytest.fixture
def fake_jira() -> Iterator[FakeJira]:
    with fake_jira_server() as jira:
        yield jira


@pytest.fixture
def with_token(memory_keyring: MemoryKeyring) -> None:
    memory_keyring.set_password("jira-gantt", JIRA_URL, TOKEN)


@pytest.fixture
def stream_example(fake_jira: FakeJira) -> FakeJira:
    """A typical stream: an epic with three stories, in-progress and closed sub-tasks, a dependency, a story without
    an estimate."""
    fake_jira.add(
        raw_issue("FD-1", "Epic", "Digital signature", category="indeterminate", started="2026-10-15"),
        raw_issue(
            "FD-2",
            "Story",
            "Contract signing",
            epic="FD-1",
            blocks=["FD-3"],
            assignee="Laura Bianchi",
            category="indeterminate",
            started="2026-10-15",
        ),
        raw_issue(
            "FD-21",
            "Sub-task",
            "Signing service",
            parent="FD-2",
            remaining_h=16,
            assignee="Laura Bianchi",
            category="indeterminate",
            started="2026-10-15",
        ),
        raw_issue(
            "FD-22",
            "Sub-task",
            "Integration tests",
            parent="FD-2",
            category="done",
            spent_h=8,
            started="2026-10-19",
            resolved="2026-10-20",
        ),
        raw_issue("FD-3", "Story", "Signed contracts archive", epic="FD-1", original_h=24, priority="High"),
        raw_issue("FD-4", "Story", "Notifications & alerts <email>", epic="FD-1"),
    )
    return fake_jira


def mapped_issues(jira: FakeJira) -> dict[str, JiraIssue]:
    """The fake Jira issues as after collection: mapped with the default workflow, with the dates from the history."""
    ids = FieldIds(story_points=STORY_POINTS, epic_link=EPIC_LINK, flagged=FLAGGED)
    workflow = Workflow()
    categories = status_categories(STATUSES)
    issues = {}
    for raw in jira.issues:
        issue = to_issue(raw, ids, workflow)
        apply_history(issue, status_transitions(raw), workflow, categories)
        if issue.flag and (change := last_flag_added(raw)) is not None:
            issue.flagged_at = change.at.date()
            issue.flag_comment = flag_comment(raw["fields"].get("comment", {}).get("comments", []), change)
        issues[issue.key] = issue
    return issues


@pytest.fixture
def client() -> "JiraClient":
    """A client of the fake Jira, with the test token."""
    from jira_gantt.jira.client import JiraClient

    return JiraClient(JIRA_URL, TOKEN)


@pytest.fixture
def store(settings: Settings, stream_example: FakeJira, client: "JiraClient") -> "StreamStore":
    """The streams folder with "Digital signature" (FD-1) created on 2026-10-22: version v001."""
    from jira_gantt.models.stream import Perimeter
    from jira_gantt.services.create_stream import CreateStreamRequest, create_stream
    from jira_gantt.services.streams import StreamStore

    request = CreateStreamRequest(name="Digital signature", perimeter=Perimeter(tickets=["FD-1"]))
    create_stream(request, client=client, settings=settings, now=NOW)
    return StreamStore(settings.streams_dir)
