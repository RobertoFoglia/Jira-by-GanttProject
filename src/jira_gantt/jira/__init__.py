"""Accesso a Jira Data Center: client REST con i soli endpoint ammessi, token nel Portachiavi."""

from jira_gantt.config import Settings
from jira_gantt.jira.client import JiraClient
from jira_gantt.jira.token import load_token


def open_client(settings: Settings) -> JiraClient:
    """Client autenticato con il token del Portachiavi."""
    return JiraClient(
        settings.jira_base_url,
        load_token(settings.jira_base_url),
        timeout_s=settings.jira_timeout_s,
        page_size=settings.jira_page_size,
    )
