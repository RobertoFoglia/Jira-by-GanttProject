"""Jira access errors. Messages never contain the token."""


class JiraError(Exception):
    """Generic Jira access error."""


class TokenMissingError(JiraError):
    def __init__(self) -> None:
        super().__init__("No Jira token in the system keyring: run `jira-by-ganttproject token set`.")


class TokenRejectedError(JiraError):
    def __init__(self) -> None:
        super().__init__(
            "Jira rejected the token (expired or revoked?): create a new one and run `jira-by-ganttproject token set`."
        )


class JiraUnreachableError(JiraError):
    def __init__(self, url: str) -> None:
        super().__init__(f"Jira does not respond at {url}: network or VPN?")


class JiraRequestError(JiraError):
    """Jira answered the request with an error (e.g. invalid JQL, unknown key)."""
