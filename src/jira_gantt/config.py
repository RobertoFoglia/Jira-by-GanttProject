"""Application settings, from `JIRA_GANTT_*` environment variables or the `.env` file.

The Jira token is not here: it lives only in the Keychain (see `jira_gantt.jira.token`).
The Jira URL has no default: it is set in `.env` (see `.env.example`), which never goes into the repository.
"""

from pathlib import Path

from pydantic import ValidationError
from pydantic_settings import BaseSettings, SettingsConfigDict


class ConfigError(Exception):
    """Missing or invalid configuration."""


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="JIRA_GANTT_", env_file=".env", extra="ignore")

    jira_url: str
    streams_dir: Path = Path("streams")
    hours_per_day: int = 8
    jira_timeout_s: float = 20.0
    jira_page_size: int = 50
    ganttproject_app: Path | None = None  # None: where it is installed by default (`services/launch.py`)

    @property
    def jira_base_url(self) -> str:
        return self.jira_url.rstrip("/")


def load_settings() -> Settings:
    """The current settings; without a Jira URL, explains where to set it."""
    try:
        return Settings()  # type: ignore[call-arg]  # values come from the environment and .env
    except ValidationError as exc:
        if any(error["loc"] == ("jira_url",) for error in exc.errors()):
            raise ConfigError(
                "Jira URL not configured: set JIRA_GANTT_JIRA_URL in the .env file (see .env.example)"
            ) from exc
        raise
