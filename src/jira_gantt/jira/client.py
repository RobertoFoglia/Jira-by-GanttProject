"""Jira Data Center REST v2 client, limited to the endpoints the project allows.

Reads: `GET /myself`, `GET /field`, `GET /status`, `POST /search` (JQL search, optionally with the status history),
`GET /user/assignable/search` (users assignable to an issue, to resolve a name of the Gantt).
The only write: `PUT /issue/{key}` with planning fields only (`update_planning`): due date, Target start/end, Start
Date, the time tracking estimates, the assignee and the Epic Link (a story moved to another epic in the Gantt). Any
other call or field is rejected here, before it reaches Jira.
"""

import re
from dataclasses import dataclass
from datetime import date
from types import TracebackType
from typing import Any, Self

import httpx

from jira_gantt.jira.errors import (
    JiraRequestError,
    JiraUnreachableError,
    TokenRejectedError,
)

API = "/rest/api/2"
_ALLOWED = frozenset(
    {
        ("GET", f"{API}/myself"),
        ("GET", f"{API}/field"),
        ("GET", f"{API}/status"),
        ("POST", f"{API}/search"),
        ("GET", f"{API}/user/assignable/search"),
    }
)
_ISSUE_PATH = re.compile(rf"^{API}/issue/[A-Z][A-Z0-9_]+-\d+$")
_WRITABLE_FIELDS = frozenset({"duedate", "timetracking", "assignee"})


@dataclass(frozen=True)
class PlanningUpdate:
    """The planning fields a push may write; None leaves a field as it is on Jira."""

    due_date: date | None = None
    target_start: date | None = None
    target_end: date | None = None
    start_date: date | None = None
    remaining_hours: int | None = None
    original_hours: int | None = None
    assignee_username: str | None = None
    epic_key: str | None = None  # "" removes the issue from its epic

    def is_empty(self) -> bool:
        return all(value is None for value in vars(self).values())


@dataclass(frozen=True)
class PlanningFields:
    """Ids of the custom planning fields of the instance; a missing one is never written."""

    target_start: str | None = None
    target_end: str | None = None
    start_date: str | None = None
    epic_link: str | None = None


class JiraClient:
    def __init__(
        self,
        base_url: str,
        token: str,
        *,
        timeout_s: float = 20.0,
        page_size: int = 50,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.page_size = page_size
        self._http = httpx.Client(
            base_url=self.base_url,
            headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
            timeout=timeout_s,
            transport=transport,
        )

    def __repr__(self) -> str:
        return f"JiraClient(base_url={self.base_url!r})"

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None
    ) -> None:
        self.close()

    def close(self) -> None:
        self._http.close()

    # -- reads -----------------------------------------------------------------------------------------

    def myself(self) -> dict[str, Any]:
        result: dict[str, Any] = self._request("GET", f"{API}/myself")
        return result

    def fields(self) -> list[dict[str, Any]]:
        result: list[dict[str, Any]] = self._request("GET", f"{API}/field")
        return result

    def statuses(self) -> list[dict[str, Any]]:
        """The statuses of the instance, with their category (To Do, In Progress, Done)."""
        result: list[dict[str, Any]] = self._request("GET", f"{API}/status")
        return result

    def project_users(self, project: str) -> list[dict[str, Any]]:
        """All the users assignable to the issues of a project, page after page."""
        users: list[dict[str, Any]] = []
        page = 1000
        while True:
            batch: list[dict[str, Any]] = self._request(
                "GET",
                f"{API}/user/assignable/search",
                params={"project": project, "username": "", "startAt": len(users), "maxResults": page},
            )
            users.extend(batch)
            if len(batch) < page:
                return users

    def assignable_users(self, key: str, query: str) -> list[dict[str, Any]]:
        """Users that can be assigned to an issue, matching a name (username, display name or e-mail)."""
        result: list[dict[str, Any]] = self._request(
            "GET", f"{API}/user/assignable/search", params={"issueKey": key, "username": query, "maxResults": 20}
        )
        return result

    def search(
        self, jql: str, fields: list[str], *, lenient: bool = False, changelog: bool = False
    ) -> list[dict[str, Any]]:
        """All the issues of a JQL, in pages of `page_size`.

        With `lenient=True` (validateQuery `false`) unknown or hidden keys do not make the search fail: they are simply
        missing from the results. In the POST body Jira Data Center accepts only a boolean (not "warn", which works
        only with GET or on recent versions).
        With `changelog=True` the change history comes too; only the status transitions are read from it.
        """
        issues: list[dict[str, Any]] = []
        start = 0
        while True:
            body: dict[str, Any] = {"jql": jql, "startAt": start, "maxResults": self.page_size, "fields": fields}
            if lenient:
                body["validateQuery"] = False
            if changelog:
                body["expand"] = ["changelog"]
            page = self._request("POST", f"{API}/search", json=body)
            batch = page.get("issues", [])
            issues.extend(batch)
            start += len(batch)
            if not batch or start >= int(page.get("total", 0)):
                return issues

    # -- the only write ------------------------------------------------------------------------------------

    def update_planning(self, key: str, update: PlanningUpdate, ids: PlanningFields) -> None:
        """Writes due date, Target start/end, Start Date, estimates, assignee and Epic Link of one issue only."""
        fields: dict[str, Any] = {}
        if update.due_date is not None:
            fields["duedate"] = update.due_date.isoformat()
        for value, field_id in (
            (update.target_start, ids.target_start),
            (update.target_end, ids.target_end),
            (update.start_date, ids.start_date),
        ):
            if value is not None and field_id:
                fields[field_id] = value.isoformat()
        tracking = {}
        if update.remaining_hours is not None:
            tracking["remainingEstimate"] = f"{update.remaining_hours}h"
        if update.original_hours is not None:
            tracking["originalEstimate"] = f"{update.original_hours}h"
        if tracking:
            fields["timetracking"] = tracking
        if update.assignee_username is not None:
            fields["assignee"] = {"name": update.assignee_username}
        if update.epic_key is not None:
            if not ids.epic_link:
                raise JiraRequestError('write not allowed: the "Epic Link" field is not known on this Jira')
            fields[ids.epic_link] = update.epic_key or None
        custom = (ids.target_start, ids.target_end, ids.start_date, ids.epic_link)
        allowed = _WRITABLE_FIELDS | {i for i in custom if i}
        if not fields or not set(fields) <= allowed:
            raise JiraRequestError(f"write not allowed by the project: {sorted(set(fields) - allowed)}")
        self._request("PUT", f"{API}/issue/{key}", json={"fields": fields})

    # -- transport -------------------------------------------------------------------------------------

    def _request(
        self, method: str, path: str, json: dict[str, Any] | None = None, params: dict[str, Any] | None = None
    ) -> Any:
        if (method, path) not in _ALLOWED and not (method == "PUT" and _ISSUE_PATH.match(path)):
            raise JiraRequestError(f"call not allowed by the project: {method} {path}")
        try:
            response = self._http.request(method, path, json=json, params=params)
        except (httpx.ConnectError, httpx.TimeoutException) as exc:
            raise JiraUnreachableError(self.base_url) from exc
        if response.status_code in (401, 403):
            raise TokenRejectedError()
        if response.status_code >= 400:
            raise JiraRequestError(_error_message(response))
        if response.status_code == 204 or not response.content:
            return None
        return response.json()


def _error_message(response: httpx.Response) -> str:
    try:
        body = response.json()
    except ValueError:
        return f"Jira answered {response.status_code}"
    messages = list(body.get("errorMessages", [])) + [f"{k}: {v}" for k, v in body.get("errors", {}).items()]
    detail = "; ".join(messages) or "no details"
    return f"Jira answered {response.status_code}: {detail}"
