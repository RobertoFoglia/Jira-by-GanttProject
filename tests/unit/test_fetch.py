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
    assert set(result.issues) == {"FD-21", "FD-2", "FD-1"}  # sub-task, its story, the epic
    assert result.seed_keys == ["FD-21"]


def test_jql_takes_results_subtasks_and_ancestors(stream_example: FakeJira, client: JiraClient) -> None:
    stream_example.queries["labels = signature"] = ["FD-2"]
    result = fetch_stream_issues(client, Perimeter(jql="labels = signature"))
    assert set(result.issues) == {"FD-2", "FD-21", "FD-22", "FD-1"}  # no FD-3 and FD-4: they are not in the JQL


def test_unknown_ticket_is_an_error(stream_example: FakeJira, client: JiraClient) -> None:
    with pytest.raises(JiraRequestError, match="FD-99"):
        fetch_stream_issues(client, Perimeter(ticket=["FD-1", "FD-99"]))


def test_unreadable_ancestor_becomes_a_warning(fake_jira: FakeJira, client: JiraClient) -> None:
    fake_jira.add(raw_issue("FD-5", "Story", epic="SEGRETO-1"))
    result = fetch_stream_issues(client, Perimeter(ticket=["FD-5"]))
    assert result.issues["FD-5"].epic_key is None
    assert any("SEGRETO-1" in warning for warning in result.warnings)


def test_dates_come_from_the_history_of_every_issue(stream_example: FakeJira, client: JiraClient) -> None:
    from datetime import date

    result = fetch_stream_issues(client, Perimeter(tickets=["FD-1"]))
    assert result.issues["FD-21"].started_at == date(2026, 10, 15)
    assert result.issues["FD-22"].started_at == date(2026, 10, 19)
    assert result.issues["FD-22"].ready_at == date(2026, 10, 20)
    assert result.issues["FD-3"].started_at is None
    # every issue: even a to-do one may have been suspended ("Suspended" is in the "new" category)
    assert stream_example.changelog_searches == ["key in (FD-1, FD-2, FD-3, FD-4, FD-21, FD-22)"]


def test_workflow_warnings_for_unmapped_or_contradicting_statuses(fake_jira: FakeJira, client: JiraClient) -> None:
    fake_jira.add(
        raw_issue("WF-1", "Task", status="Working"),
        raw_issue("WF-2", "Task", status="Strange", category="indeterminate"),
        raw_issue("WF-3", "Task", status="Approved"),
    )
    result = fetch_stream_issues(client, Perimeter(tickets=["WF-1", "WF-2", "WF-3"]))
    assert result.issues["WF-1"].phase == "in progress"  # the workflow fixes Jira's mistake
    assert any("'Working' is in the Jira category 'done'" in w for w in result.warnings)
    assert any("'Strange' is not in the stream workflow" in w for w in result.warnings)
    assert not any("Approved" in w for w in result.warnings)
