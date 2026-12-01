"""The personal Jira token (PAT), kept only in the system keyring through `keyring`.

Service `jira-gantt` (the name before the rename, kept so the saved tokens stay), username = Jira URL. The value is
never printed, never logged and never passed on the command line.
"""

import keyring
import keyring.errors

from jira_gantt.jira.errors import TokenMissingError

SERVICE = "jira-gantt"


def save_token(jira_url: str, token: str) -> None:
    keyring.set_password(SERVICE, jira_url, token.strip())


def load_token(jira_url: str) -> str:
    token = keyring.get_password(SERVICE, jira_url)
    if not token:
        raise TokenMissingError()
    return str(token)


def delete_token(jira_url: str) -> bool:
    """Removes the token from the system keyring. False if it was not there."""
    try:
        keyring.delete_password(SERVICE, jira_url)
    except keyring.errors.PasswordDeleteError:
        return False
    return True
