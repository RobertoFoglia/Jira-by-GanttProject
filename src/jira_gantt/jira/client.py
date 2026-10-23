"""Jira Data Center REST v2 client, limited to the endpoints the project allows.

Reads: `GET /myself`, `GET /field`, `GET /status`, `POST /search` (JQL search, optionally with the status history).
Writing due dates and estimates for the import will come with that feature. Any other call is rejected here, before it
reaches Jira.
"""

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
    }
)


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

    # -- transport -------------------------------------------------------------------------------------

    def _request(self, method: str, path: str, json: dict[str, Any] | None = None) -> Any:
        if (method, path) not in _ALLOWED:
            raise JiraRequestError(f"call not allowed by the project: {method} {path}")
        try:
            response = self._http.request(method, path, json=json)
        except (httpx.ConnectError, httpx.TimeoutException) as exc:
            raise JiraUnreachableError(self.base_url) from exc
        if response.status_code in (401, 403):
            raise TokenRejectedError()
        if response.status_code >= 400:
            raise JiraRequestError(_error_message(response))
        return response.json()


def _error_message(response: httpx.Response) -> str:
    try:
        body = response.json()
    except ValueError:
        return f"Jira answered {response.status_code}"
    messages = list(body.get("errorMessages", [])) + [f"{k}: {v}" for k, v in body.get("errors", {}).items()]
    detail = "; ".join(messages) or "no details"
    return f"Jira answered {response.status_code}: {detail}"
