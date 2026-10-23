import pytest

from jira_gantt.jira.client import JiraClient
from jira_gantt.jira.errors import JiraRequestError
from jira_gantt.models.stream import Perimeter
from jira_gantt.services.fetch import fetch_stream_issues
from tests.conftest import JIRA_URL, TOKEN, FakeJira, raw_issue


@pytest.fixture
def client() -> JiraClient:
    return JiraClient(JIRA_URL, TOKEN)


def test_ticket_list_takes_everything_below_each_ticket(stream_example: FakeJira, client: JiraClient) -> None:
    result = fetch_stream_issues(client, Perimeter(ticket=["FD-1"]))
    assert list(result.issues) == ["FD-1", "FD-2", "FD-3", "FD-4", "FD-21", "FD-22"]
    assert result.seed_keys == ["FD-1"]
    assert result.field_ids.epic_link == "customfield_10100"


def test_ticket_list_adds_missing_ancestors(stream_example: FakeJira, client: JiraClient) -> None:
    result = fetch_stream_issues(client, Perimeter(ticket=["FD-21"]))
    assert set(result.issues) == {"FD-21", "FD-2", "FD-1"}  # sotto-task, la sua storia, l'epica
    assert result.seed_keys == ["FD-21"]


def test_jql_takes_results_subtasks_and_ancestors(stream_example: FakeJira, client: JiraClient) -> None:
    stream_example.queries["labels = firma"] = ["FD-2"]
    result = fetch_stream_issues(client, Perimeter(jql="labels = firma"))
    assert set(result.issues) == {"FD-2", "FD-21", "FD-22", "FD-1"}  # niente FD-3 e FD-4: non sono nella JQL


def test_unknown_ticket_is_an_error(stream_example: FakeJira, client: JiraClient) -> None:
    with pytest.raises(JiraRequestError, match="FD-99"):
        fetch_stream_issues(client, Perimeter(ticket=["FD-1", "FD-99"]))


def test_unreadable_ancestor_becomes_a_warning(fake_jira: FakeJira, client: JiraClient) -> None:
    fake_jira.add(raw_issue("FD-5", "Story", epic="SEGRETO-1"))
    result = fetch_stream_issues(client, Perimeter(ticket=["FD-5"]))
    assert result.issues["FD-5"].epic_key is None
    assert any("SEGRETO-1" in warning for warning in result.warnings)


def test_start_dates_come_from_history_only_for_started_issues(stream_example: FakeJira, client: JiraClient) -> None:
    from datetime import date

    result = fetch_stream_issues(client, Perimeter(ticket=["FD-1"]))
    assert result.issues["FD-21"].started_at == date(2026, 10, 15)
    assert result.issues["FD-22"].started_at == date(2026, 10, 19)
    assert result.issues["FD-3"].started_at is None  # da fare: lo storico non si chiede
    assert stream_example.changelog_searches == ["key in (FD-1, FD-2, FD-21, FD-22)"]  # né FD-3 né FD-4
