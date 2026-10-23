"""Impostazioni dell'applicazione, da variabili d'ambiente `JIRA_GANTT_*` o dal file `.env`.

Il token di Jira non sta qui: vive solo nel Portachiavi (vedi `jira_gantt.jira.token`).
L'URL di Jira non ha un valore predefinito: si imposta in `.env` (vedi `.env.example`), che non va nel repository.
"""

from pathlib import Path

from pydantic import ValidationError
from pydantic_settings import BaseSettings, SettingsConfigDict


class ConfigError(Exception):
    """Configurazione mancante o non valida."""


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="JIRA_GANTT_", env_file=".env", extra="ignore")

    jira_url: str
    streams_dir: Path = Path("streams")
    hours_per_day: int = 8
    jira_timeout_s: float = 20.0
    jira_page_size: int = 50

    @property
    def jira_base_url(self) -> str:
        return self.jira_url.rstrip("/")


def load_settings() -> Settings:
    """Le impostazioni correnti; senza URL di Jira spiega dove impostarlo."""
    try:
        return Settings()  # type: ignore[call-arg]  # i valori arrivano da ambiente e .env
    except ValidationError as exc:
        if any(error["loc"] == ("jira_url",) for error in exc.errors()):
            raise ConfigError(
                "URL di Jira non configurato: imposta JIRA_GANTT_JIRA_URL nel file .env (vedi .env.example)"
            ) from exc
        raise
