"""Il token personale di Jira (PAT), custodito solo nel Portachiavi tramite `keyring`.

Servizio `jira-gantt`, utente = URL di Jira. Il valore non si stampa, non si registra nei log
e non passa mai dalla riga di comando.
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
    """Toglie il token dal Portachiavi. False se non c'era."""
    try:
        keyring.delete_password(SERVICE, jira_url)
    except keyring.errors.PasswordDeleteError:
        return False
    return True
