"""The `jira-gantt` commands. No logic here: read the arguments, call a service, show the outcome."""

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

app = typer.Typer(help="Follows project streams between Jira and GanttProject.", no_args_is_help=True)
token_app = typer.Typer(help="Personal Jira token, kept in the Keychain.", no_args_is_help=True)
stream_app = typer.Typer(help="Project streams: sets of Jira epics or tickets.", no_args_is_help=True)
app.add_typer(token_app, name="token")
app.add_typer(stream_app, name="stream")

console = Console(soft_wrap=True)  # no forced line breaks: messages stay on one line


@contextmanager
def _errors() -> Iterator[None]:
    """Turns expected errors into a message and exit code 1, without a traceback."""
    try:
        yield
    except (ConfigError, JiraError, StreamError, GanValidationError) as exc:
        console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(1) from exc
    except ValidationError as exc:
        details = "; ".join(str(error["msg"]).removeprefix("Value error, ") for error in exc.errors())
        console.print(f"[red]Invalid data:[/red] {details}")
        raise typer.Exit(1) from exc


@app.callback(invoke_without_command=True)
def main(
    version: Annotated[bool, typer.Option("--version", help="Show the version and exit.")] = False,
) -> None:
    if version:
        console.print(f"jira-gantt {__version__}")
        raise typer.Exit()


# -- token -------------------------------------------------------------------------------------------------


def _settings() -> Settings:
    with _errors():
        return load_settings()


@token_app.command("set")
def token_set() -> None:
    """Asks for the token (without showing it), checks it on Jira and saves it in the Keychain."""
    settings = _settings()
    token = typer.prompt("Personal Jira token", hide_input=True)
    with _errors(), JiraClient(settings.jira_base_url, token, timeout_s=settings.jira_timeout_s) as client:
        user = client.myself()
    save_token(settings.jira_base_url, token)
    console.print(f"Token saved in the Keychain. Jira user: [bold]{user.get('displayName', '?')}[/bold]")


@token_app.command("check")
def token_check() -> None:
    """Tries the Keychain token on Jira and shows the user, never the token."""
    settings = _settings()
    with _errors(), open_client(settings) as client:
        user = client.myself()
    console.print(f"Token valid. Jira user: [bold]{user.get('displayName', '?')}[/bold]")


@token_app.command("delete")
def token_delete() -> None:
    """Removes the token from the Keychain."""
    settings = _settings()
    if delete_token(settings.jira_base_url):
        console.print("Token removed from the Keychain.")
    else:
        console.print("No token to remove.")


# -- stream ------------------------------------------------------------------------------------------------


@stream_app.command("create")
def stream_create(
    name: Annotated[str, typer.Argument(help='Stream name, e.g. "Digital signature".')],
    tickets: Annotated[
        list[str] | None,
        typer.Option("--ticket", "-t", help="Jira tickets (repeatable, or comma-separated)."),
    ] = None,
    jql: Annotated[str | None, typer.Option("--jql", help="JQL query defining the perimeter.")] = None,
    slug: Annotated[str | None, typer.Option(help="Stream identifier; derived from the name by default.")] = None,
    description: Annotated[str, typer.Option("--description", help="Stream description.")] = "",
    start_date: Annotated[
        str | None,
        typer.Option("--start-date", help="YYYY-MM-DD; today by default.", metavar="YYYY-MM-DD"),
    ] = None,
) -> None:
    """Creates a stream from a list of tickets or a JQL, with the first version of the .gan."""
    settings = _settings()
    keys = [key for value in tickets or [] for key in value.split(",")]
    with _errors():
        request = CreateStreamRequest(
            name=name,
            perimeter=Perimeter(tickets=keys, jql=jql),
            slug=slug,
            description=description,
            start_date=_parse_date(start_date),
        )
        with open_client(settings) as client:
            result = create_stream(request, client=client, settings=settings, now=clock.now())
    summary = result.summary
    console.print(f"Stream [bold]{result.definition.name}[/bold] ({result.definition.slug}) created.")
    console.print(f"  {summary.version}: {result.gan}")
    console.print(f"  issues: {summary.total} ({summary.done} closed), to estimate: {len(summary.to_estimate)}")
    console.print(f"  report: {result.report}")
    console.print(f"problems: {summary.problems}")


def _parse_date(value: str | None) -> date | None:
    if value is None:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise StreamError(f"invalid date: {value!r} (format YYYY-MM-DD)") from exc
