"""Errori dell'accesso a Jira. I messaggi non contengono mai il token."""


class JiraError(Exception):
    """Errore generico dell'accesso a Jira."""


class TokenMissingError(JiraError):
    def __init__(self) -> None:
        super().__init__("Nessun token Jira nel Portachiavi: eseguire `jira-gantt token imposta`.")


class TokenRejectedError(JiraError):
    def __init__(self) -> None:
        super().__init__(
            "Jira ha rifiutato il token (scaduto o revocato?): crearne uno nuovo e "
            "rieseguire `jira-gantt token imposta`."
        )


class JiraUnreachableError(JiraError):
    def __init__(self, url: str) -> None:
        super().__init__(f"Jira non risponde su {url}: rete o VPN?")


class JiraRequestError(JiraError):
    """Jira ha risposto con un errore alla richiesta (es. JQL non valida, chiave inesistente)."""
