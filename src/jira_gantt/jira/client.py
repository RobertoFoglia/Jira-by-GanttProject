"""Client REST v2 di Jira Data Center, limitato agli endpoint ammessi dal progetto.

Letture: `GET /myself`, `GET /field`, `GET /status`, `POST /search` (ricerca JQL, anche con lo storico degli
stati). La scrittura di scadenze e stime per l'import
arriverà con la sua funzionalità. Ogni altra chiamata è rifiutata qui, prima di raggiungere Jira.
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

    # -- letture ---------------------------------------------------------------------------------------

    def myself(self) -> dict[str, Any]:
        result: dict[str, Any] = self._request("GET", f"{API}/myself")
        return result

    def fields(self) -> list[dict[str, Any]]:
        result: list[dict[str, Any]] = self._request("GET", f"{API}/field")
        return result

    def statuses(self) -> list[dict[str, Any]]:
        """Gli stati dell'istanza, con la loro categoria (Da fare, In corso, Completato)."""
        result: list[dict[str, Any]] = self._request("GET", f"{API}/status")
        return result

    def search(
        self, jql: str, fields: list[str], *, lenient: bool = False, changelog: bool = False
    ) -> list[dict[str, Any]]:
        """Tutte le issue di una JQL, a pagine di `page_size`.

        Con `lenient=True` (validateQuery `false`) le chiavi inesistenti o non visibili non fanno fallire la ricerca:
        semplicemente non compaiono nei risultati. Nel corpo della POST, Jira Data Center accetta solo un booleano
        (non «warn», che vale solo in GET o sulle versioni recenti).
        Con `changelog=True` arriva anche lo storico delle modifiche, da cui si legge solo il passaggio di stato.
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

    # -- trasporto -------------------------------------------------------------------------------------

    def _request(self, method: str, path: str, json: dict[str, Any] | None = None) -> Any:
        if (method, path) not in _ALLOWED:
            raise JiraRequestError(f"chiamata non ammessa dal progetto: {method} {path}")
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
        return f"Jira ha risposto {response.status_code}"
    messages = list(body.get("errorMessages", [])) + [f"{k}: {v}" for k, v in body.get("errors", {}).items()]
    detail = "; ".join(messages) or "nessun dettaglio"
    return f"Jira ha risposto {response.status_code}: {detail}"
