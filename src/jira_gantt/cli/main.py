"""Comandi `jira-gantt`. Nessuna logica qui: si leggono gli argomenti, si chiama un servizio, si mostra l'esito."""

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date
from typing import Annotated

import typer
from pydantic import ValidationError
from rich.console import Console

from jira_gantt import __version__, clock
from jira_gantt.config import ConfigError, Settings, load_settings
from jira_gantt.gan import GanValidationError
from jira_gantt.jira import open_client
from jira_gantt.jira.client import JiraClient
from jira_gantt.jira.errors import JiraError
from jira_gantt.jira.token import delete_token, save_token
from jira_gantt.models.stream import Perimeter
from jira_gantt.services.create_stream import CreateStreamRequest, create_stream
from jira_gantt.services.streams import StreamError

app = typer.Typer(help="Segue gli stream di progetto tra Jira e GanttProject.", no_args_is_help=True)
token_app = typer.Typer(help="Token personale di Jira, custodito nel Portachiavi.", no_args_is_help=True)
stream_app = typer.Typer(help="Stream di progetto: insiemi di epiche o ticket Jira.", no_args_is_help=True)
app.add_typer(token_app, name="token")
app.add_typer(stream_app, name="stream")

console = Console(soft_wrap=True)  # niente a capo forzati: i messaggi restano su una riga


@contextmanager
def _errors() -> Iterator[None]:
    """Traduce gli errori attesi in un messaggio e in un codice di uscita 1, senza traceback."""
    try:
        yield
    except (ConfigError, JiraError, StreamError, GanValidationError) as exc:
        console.print(f"[red]Errore:[/red] {exc}")
        raise typer.Exit(1) from exc
    except ValidationError as exc:
        details = "; ".join(str(error["msg"]).removeprefix("Value error, ") for error in exc.errors())
        console.print(f"[red]Dati non validi:[/red] {details}")
        raise typer.Exit(1) from exc


@app.callback(invoke_without_command=True)
def main(
    version: Annotated[bool, typer.Option("--version", help="Mostra la versione ed esce.")] = False,
) -> None:
    if version:
        console.print(f"jira-gantt {__version__}")
        raise typer.Exit()


# -- token -------------------------------------------------------------------------------------------------


def _settings() -> Settings:
    with _errors():
        return load_settings()


@token_app.command("imposta")
def token_set() -> None:
    """Chiede il token (senza mostrarlo), lo verifica su Jira e lo salva nel Portachiavi."""
    settings = _settings()
    token = typer.prompt("Token personale di Jira", hide_input=True)
    with _errors(), JiraClient(settings.jira_base_url, token, timeout_s=settings.jira_timeout_s) as client:
        user = client.myself()
    save_token(settings.jira_base_url, token)
    console.print(f"Token salvato nel Portachiavi. Utente Jira: [bold]{user.get('displayName', '?')}[/bold]")


@token_app.command("verifica")
def token_check() -> None:
    """Prova il token del Portachiavi su Jira e mostra l'utente, mai il token."""
    settings = _settings()
    with _errors(), open_client(settings) as client:
        user = client.myself()
    console.print(f"Token valido. Utente Jira: [bold]{user.get('displayName', '?')}[/bold]")


@token_app.command("cancella")
def token_delete() -> None:
    """Toglie il token dal Portachiavi."""
    settings = _settings()
    if delete_token(settings.jira_base_url):
        console.print("Token tolto dal Portachiavi.")
    else:
        console.print("Nessun token da togliere.")


# -- stream ------------------------------------------------------------------------------------------------


@stream_app.command("crea")
def stream_create(
    name: Annotated[str, typer.Argument(help="Nome dello stream, es. «Firma digitale».")],
    tickets: Annotated[
        list[str] | None,
        typer.Option("--ticket", "-t", help="Ticket Jira (ripetibile, o separati da virgola)."),
    ] = None,
    jql: Annotated[str | None, typer.Option("--jql", help="Query JQL che definisce il perimetro.")] = None,
    slug: Annotated[str | None, typer.Option(help="Identificativo dello stream; di default dal nome.")] = None,
    description: Annotated[str, typer.Option("--descrizione", help="Descrizione dello stream.")] = "",
    start_date: Annotated[
        str | None,
        typer.Option("--data-partenza", help="AAAA-MM-GG; di default oggi.", metavar="AAAA-MM-GG"),
    ] = None,
) -> None:
    """Crea uno stream da una lista di ticket o da una JQL, con la prima versione del .gan."""
    settings = _settings()
    keys = [key for value in tickets or [] for key in value.split(",")]
    with _errors():
        request = CreateStreamRequest(
            name=name,
            perimeter=Perimeter(ticket=keys, jql=jql),
            slug=slug,
            description=description,
            start_date=_parse_date(start_date),
        )
        with open_client(settings) as client:
            result = create_stream(request, client=client, settings=settings, now=clock.now())
    summary = result.summary
    console.print(f"Stream [bold]{result.definition.name}[/bold] ({result.definition.slug}) creato.")
    console.print(f"  {summary.version}: {result.gan}")
    console.print(f"  issue: {summary.total} ({summary.done} chiuse), da stimare: {len(summary.to_estimate)}")
    console.print(f"  report: {result.report}")
    console.print(f"problemi: {summary.problems}")


def _parse_date(value: str | None) -> date | None:
    if value is None:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise StreamError(f"data non valida: {value!r} (formato AAAA-MM-GG)") from exc
