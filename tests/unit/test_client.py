import httpx
import pytest
import respx

from jira_gantt.jira.client import JiraClient
from jira_gantt.jira.errors import JiraRequestError, JiraUnreachableError, TokenRejectedError
from tests.conftest import JIRA_URL, TOKEN


@pytest.fixture
def client() -> JiraClient:
    return JiraClient(JIRA_URL, TOKEN, page_size=2)


@respx.mock
def test_bearer_token_and_pagination(client: JiraClient) -> None:
    pages = [
        {"total": 3, "issues": [{"key": "A-1"}, {"key": "A-2"}]},
        {"total": 3, "issues": [{"key": "A-3"}]},
    ]
    route = respx.post(f"{JIRA_URL}/rest/api/2/search").mock(
        side_effect=[httpx.Response(200, json=page) for page in pages]
    )
    issues = client.search("project = A", ["summary"])
    assert [i["key"] for i in issues] == ["A-1", "A-2", "A-3"]
    assert route.calls[0].request.headers["Authorization"] == f"Bearer {TOKEN}"
    assert b'"startAt":2' in route.calls[1].request.content


@respx.mock
def test_lenient_search_disables_query_validation(client: JiraClient) -> None:
    route = respx.post(f"{JIRA_URL}/rest/api/2/search").mock(
        return_value=httpx.Response(200, json={"total": 0, "issues": []})
    )
    client.search("key in (A-1)", ["summary"], lenient=True)
    assert b'"validateQuery":false' in route.calls[0].request.content


@respx.mock
@pytest.mark.parametrize("status", [401, 403])
def test_rejected_token(client: JiraClient, status: int) -> None:
    respx.get(f"{JIRA_URL}/rest/api/2/myself").mock(return_value=httpx.Response(status))
    with pytest.raises(TokenRejectedError) as error:
        client.myself()
    assert TOKEN not in str(error.value)


@respx.mock
def test_unreachable_jira(client: JiraClient) -> None:
    respx.get(f"{JIRA_URL}/rest/api/2/myself").mock(side_effect=httpx.ConnectError("vpn"))
    with pytest.raises(JiraUnreachableError, match="VPN"):
        client.myself()


@respx.mock
def test_jira_error_messages_are_reported(client: JiraClient) -> None:
    respx.post(f"{JIRA_URL}/rest/api/2/search").mock(
        return_value=httpx.Response(400, json={"errorMessages": ["Errore nella JQL"], "errors": {}})
    )
    with pytest.raises(JiraRequestError, match="Errore nella JQL"):
        client.search("project = ", ["summary"])


def test_only_allowed_calls(client: JiraClient) -> None:
    with pytest.raises(JiraRequestError, match="non ammessa"):
        client._request("DELETE", "/rest/api/2/issue/A-1")


def test_repr_does_not_show_token(client: JiraClient) -> None:
    assert TOKEN not in repr(client)
