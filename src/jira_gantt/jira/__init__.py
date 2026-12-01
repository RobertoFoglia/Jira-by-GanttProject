"""Jira Data Center access: REST client limited to the allowed endpoints, token in the system keyring."""

from jira_gantt.config import Settings
from jira_gantt.jira.client import JiraClient
from jira_gantt.jira.token import load_token


def open_client(settings: Settings) -> JiraClient:
    """Client authenticated with the token from the system keyring."""
    return JiraClient(
        settings.jira_base_url,
        load_token(settings.jira_base_url),
        timeout_s=settings.jira_timeout_s,
        page_size=settings.jira_page_size,
    )
