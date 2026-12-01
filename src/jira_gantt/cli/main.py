"""The `jira-by-ganttproject` commands (also `jira-gantt`, the short name). No logic here: read the arguments, call
a service, show the outcome."""

import io
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from typing import Annotated, NoReturn

import typer
from pydantic import ValidationError
from rich import box
from rich.console import Console
from rich.markup import escape
from rich.table import Table

from jira_gantt import __version__, clock
from jira_gantt.config import ConfigError, Settings, load_settings
from jira_gantt.gan import GanValidationError
from jira_gantt.jira import open_client
from jira_gantt.jira.client import JiraClient
from jira_gantt.jira.errors import JiraError
from jira_gantt.jira.token import delete_token, save_token
from jira_gantt.models.stream import Perimeter
from jira_gantt.services.create_stream import CreateStreamRequest, create_stream
from jira_gantt.services.launch import open_files, open_in_ganttproject
from jira_gantt.services.perimeter import PerimeterEdit, edit_perimeter
from jira_gantt.services.pull import PullResult, PullSummary, pull_stream
from jira_gantt.services.push import PushPreview, PushResult, apply_push, preview_push
from jira_gantt.services.status_report import status_report
from jira_gantt.services.streams import StreamError, StreamStore
from jira_gantt.services.targets import Target, resolve_folder, resolve_targets
from jira_gantt.services.versions import list_versions, rollback

SHOWN = 15  # issues listed per section in the terminal; the report has them all

app = typer.Typer(help="Follows project streams between Jira and GanttProject.", no_args_is_help=True)
token_app = typer.Typer(help="Personal Jira token, kept in the system keyring.", no_args_is_help=True)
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


def _fail(message: str) -> NoReturn:
    console.print(f"[red]Error:[/red] {message}")
    raise typer.Exit(1)


@app.callback(invoke_without_command=True)
def main(
    version: Annotated[bool, typer.Option("--version", help="Show the version and exit.")] = False,
) -> None:
    if version:
        console.print(f"jira-by-ganttproject {__version__}")
        raise typer.Exit()


# -- token -------------------------------------------------------------------------------------------------


StreamsDir = Annotated[
    Path | None,
    typer.Option("--streams-dir", help="Folder of the streams; JIRA_GANTT_STREAMS_DIR or ./streams by default."),
]


def _settings(streams_dir: Path | None = None) -> Settings:
    with _errors():
        return _with_streams_dir(load_settings(), streams_dir)


def _with_streams_dir(settings: Settings, streams_dir: Path | None) -> Settings:
    """The settings with the streams folder given on the command line, if any."""
    return settings if streams_dir is None else settings.model_copy(update={"streams_dir": streams_dir})


@token_app.command("set")
def token_set() -> None:
    """Asks for the token (without showing it), checks it on Jira and saves it in the system keyring."""
    settings = _settings()
    token = typer.prompt("Personal Jira token", hide_input=True)
    with _errors(), JiraClient(settings.jira_base_url, token, timeout_s=settings.jira_timeout_s) as client:
        user = client.myself()
    save_token(settings.jira_base_url, token)
    console.print(f"Token saved in the system keyring. Jira user: [bold]{user.get('displayName', '?')}[/bold]")


@token_app.command("check")
def token_check() -> None:
    """Tries the token of the system keyring on Jira and shows the user, never the token."""
    settings = _settings()
    with _errors(), open_client(settings) as client:
        user = client.myself()
    console.print(f"Token valid. Jira user: [bold]{user.get('displayName', '?')}[/bold]")


@token_app.command("delete")
def token_delete() -> None:
    """Removes the token from the system keyring."""
    settings = _settings()
    if delete_token(settings.jira_base_url):
        console.print("Token removed from the system keyring.")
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
    jqls: Annotated[list[str] | None, typer.Option("--jql", help="JQL query in the perimeter (repeatable).")] = None,
    slug: Annotated[str | None, typer.Option(help="Stream identifier; derived from the name by default.")] = None,
    description: Annotated[str, typer.Option("--description", help="Stream description.")] = "",
    start_date: Annotated[
        str | None,
        typer.Option("--start-date", help="YYYY-MM-DD; today by default.", metavar="YYYY-MM-DD"),
    ] = None,
    streams_dir: StreamsDir = None,
) -> None:
    """Creates a stream from tickets and/or JQL queries, with the first version of the .gan."""
    settings = _settings(streams_dir)
    with _errors():
        request = CreateStreamRequest(
            name=name,
            perimeter=Perimeter(tickets=_keys(tickets), jqls=jqls or []),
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
    _latest(result.latest, result.latest_warning)
    console.print(f"problems: {summary.problems}")
    _attention(summary.attention, summary.at_risk, result.latest_report, flagged=summary.flagged)


@stream_app.command("show")
def stream_show(
    slug: Annotated[str, typer.Argument(help="Stream identifier.")], streams_dir: StreamsDir = None
) -> None:
    """Shows the definition of a stream: perimeter, exclusions and their history."""
    settings = _settings(streams_dir)
    with _errors():
        definition = StreamStore(settings.streams_dir).load(slug)
    console.print(f"[bold]{definition.name}[/bold] ({definition.slug})")
    if definition.description:
        console.print(f"  {definition.description}")
    console.print(f"  tickets: {', '.join(definition.perimeter.tickets) or '-'}")
    for jql in definition.perimeter.jqls:
        console.print(f"  JQL: {jql}")
    console.print(f"  excluded: {', '.join(definition.perimeter.exclude) or '-'}")
    console.print(f"  file: {StreamStore(settings.streams_dir).directory(slug) / 'stream.toml'}")
    for change in definition.perimeter_history:
        console.print(f"  {change.at:%Y-%m-%d %H:%M} {change.change}")


@stream_app.command("add")
def stream_add(
    slug: Annotated[str, typer.Argument(help="Stream identifier.")],
    tickets: Annotated[list[str] | None, typer.Option("--ticket", "-t", help="Jira tickets to add.")] = None,
    jqls: Annotated[list[str] | None, typer.Option("--jql", help="JQL queries to add.")] = None,
    streams_dir: StreamsDir = None,
) -> None:
    """Adds tickets or JQL queries to the perimeter; the issues enter the Gantt at the next pull."""
    _edit(slug, PerimeterEdit(add_tickets=_keys(tickets), add_jqls=jqls or []), streams_dir)


@stream_app.command("remove")
def stream_remove(
    slug: Annotated[str, typer.Argument(help="Stream identifier.")],
    tickets: Annotated[list[str] | None, typer.Option("--ticket", "-t", help="Jira tickets to remove.")] = None,
    jqls: Annotated[list[str] | None, typer.Option("--jql", help="JQL queries to remove.")] = None,
    streams_dir: StreamsDir = None,
) -> None:
    """Removes tickets or JQL queries; their issues leave the Gantt at the next pull."""
    _edit(slug, PerimeterEdit(remove_tickets=_keys(tickets), remove_jqls=jqls or []), streams_dir)


@stream_app.command("exclude")
def stream_exclude(
    slug: Annotated[str, typer.Argument(help="Stream identifier.")],
    keys: Annotated[list[str], typer.Argument(help="Issues to leave out, even if a ticket or a JQL finds them.")],
    streams_dir: StreamsDir = None,
) -> None:
    """Leaves issues out of the stream (with their sub-tasks)."""
    _edit(slug, PerimeterEdit(exclude=_keys(keys)), streams_dir)


@stream_app.command("include")
def stream_include(
    slug: Annotated[str, typer.Argument(help="Stream identifier.")],
    keys: Annotated[list[str], typer.Argument(help="Excluded issues to bring back.")],
    streams_dir: StreamsDir = None,
) -> None:
    """Brings back issues excluded earlier."""
    _edit(slug, PerimeterEdit(include=_keys(keys)), streams_dir)


def _edit(slug: str, edit: PerimeterEdit, streams_dir: Path | None) -> None:
    settings = _settings(streams_dir)
    with _errors():
        definition = edit_perimeter(StreamStore(settings.streams_dir), slug, edit, clock.now())
    console.print(f"Perimeter of [bold]{slug}[/bold] updated: {definition.perimeter.describe()}")
    console.print("The changes reach the Gantt at the next `jira-by-ganttproject pull`.")


# -- versions ----------------------------------------------------------------------------------------------


@app.command("pull")
def pull(
    slug: Annotated[str, typer.Argument(help="Stream identifier.")],
    merge: Annotated[
        bool, typer.Option("--merge", help="Keep the planning changes not yet pushed to Jira and pull anyway.")
    ] = False,
    streams_dir: StreamsDir = None,
) -> None:
    """Adds a new version of the stream with the updates from Jira (the latest version is never touched)."""
    settings = _settings(streams_dir)
    with _errors(), open_client(settings) as client:
        result = pull_stream(slug, client=client, settings=settings, now=clock.now(), merge=merge)
    _print_pull(result, console)


def _print_pull(result: PullResult, out: Console) -> None:
    s = result.summary
    out.print(f"Stream [bold]{result.definition.name}[/bold]: {s.version} built on {s.previous}.")
    out.print(f"  {result.gan.gan}")
    out.print(
        f"  new: {len(s.added)}, dates moved: {len(s.moved)}, status changes: {len(s.status_changes)}, "
        f"renamed: {len(s.renamed)}, moved in the tree: {len(s.restructured)}, removed: {len(s.removed)}, "
        f"Jira values not applied: {len(s.divergences)}"
    )
    out.print(f"  baseline: {s.baseline or 'none, no date changed'}")
    if s.kept_changes:
        kept = f"[yellow]kept in the .gan, not yet pushed: {len(s.kept_changes)}[/yellow]"
        out.print(f"  {kept} (`jira-by-ganttproject push`)")
    _latest(result.latest, result.latest_warning, out)
    _tree(s, out)
    _attention(s.red, s.at_risk, result.latest_report, out, s.flagged)


def _tree(s: PullSummary, out: Console) -> None:
    """What changed in the tree: issues moved as on Jira, moves kept from the Gantt, issues removed."""
    if s.restructured:
        out.print(f"\n[bold]Moved in the tree, as on Jira ({len(s.restructured)})[/bold]")
        for key, before, after in s.restructured[:SHOWN]:
            out.print(f"  {key}: under {escape(before)} ⇒ under {escape(after)}")
        _more(len(s.restructured), out)
    if s.kept_moves:
        out.print(f"\n[bold yellow]Moved by hand in the Gantt, kept ({len(s.kept_moves)})[/bold yellow]")
        for key, gantt, jira, both in s.kept_moves[:SHOWN]:
            note = " [yellow](moved on Jira too)[/yellow]" if both else ""
            out.print(f"  {key}: under {escape(gantt)} in the Gantt, under {escape(jira)} on Jira{note}")
        _more(len(s.kept_moves), out)
        out.print("  `jira-by-ganttproject push` writes them to Jira.")
    if s.removed:
        out.print(f"\n[bold]Removed from the Gantt ({len(s.removed)})[/bold]")
        for key, name, reason in s.removed[:SHOWN]:
            out.print(f"  {key} — {escape(name)}: {escape(reason)}")
        _more(len(s.removed), out)


@app.command("push")
def push(
    slug: Annotated[str, typer.Argument(help="Stream identifier.")],
    apply: Annotated[bool, typer.Option("--apply", help="Write to Jira after the preview and a confirmation.")] = False,
    yes: Annotated[
        bool,
        typer.Option(
            "--yes", help="With --apply: do not ask for confirmation, unless issues are blocked, late or at risk."
        ),
    ] = False,
    streams_dir: StreamsDir = None,
) -> None:
    """Writes the planning of the latest .gan to Jira: preview first, then --apply. Due dates, Target start/end,
    Start Date and remaining estimate only."""
    settings = _settings(streams_dir)
    with _errors(), open_client(settings) as client:
        preview = preview_push(slug, client=client, settings=settings, today=clock.now().date())
        _print_push_preview(preview, console)
        if not preview.issues:
            return
        if not apply:
            console.print("Preview only: nothing written. Run again with --apply to write to Jira.")
            return
        points = preview.attention_points
        question = f"Write {len(preview.issues)} issues to Jira?"
        if points:  # always the user's decision, even with --yes
            question = f"{points} points of attention listed above. Push anyway? {question}"
        if (points or not yes) and not typer.confirm(question, default=False):
            console.print("Nothing written.")
            raise typer.Exit(1)
        result = apply_push(preview, client=client, settings=settings, now=clock.now())
    _print_push_result(result, console)
    if result.failed:
        raise typer.Exit(1)


def _print_push_preview(preview: PushPreview, out: Console) -> None:
    table = Table(title=f"Push of {preview.version.label} to Jira", box=box.SIMPLE_HEAD)
    for column in ("Issue", "Field", "On Jira", "From the Gantt", "Note"):
        table.add_column(column)
    for change in preview.changes:
        note = "changed on Jira after the last pull" if change.changed_on_jira else ""
        table.add_row(change.key, change.field, change.jira_value, change.new_value, note)
    out.print(table)
    out.print(f"issues to update: {len(preview.issues)}; not touched: {len(preview.skipped)}")
    if preview.missing_fields:
        out.print(f"fields missing on this Jira, not written: {', '.join(preview.missing_fields)}")
    if preview.manual_moves:
        out.print(f"\n[bold yellow]To move by hand on Jira ({len(preview.manual_moves)})[/bold yellow]")
        for key, now, wanted in preview.manual_moves[:SHOWN]:
            out.print(f"  {key}: sub-task of {now} on Jira, of {wanted} in the Gantt")
        out.print("  Jira moves sub-tasks only by hand (Move): the push cannot write them.")
        _more(len(preview.manual_moves), out)
    _attention(preview.attention.red, preview.attention.at_risk, preview.report, out, preview.attention.flagged)
    if not preview.issues:
        out.print("Nothing to write: Jira already has the planning of the .gan.")


def _print_push_result(result: PushResult, out: Console) -> None:
    out.print(f"Written: {len(result.written)}; failed: {len(result.failed)}.")
    for key, error in result.failed:
        out.print(f"  [red]{key}[/red]: {escape(error)}")
    out.print(f"[bold]Check the push log:[/bold] {result.latest_log}")
    out.print(f"  kept in the history: {result.log}")


@app.command("status")
def status(
    slug: Annotated[str, typer.Argument(help="Stream identifier.")],
    baseline: Annotated[
        str | None, typer.Option("--baseline", help='Baseline to compare with; by default the latest "Week" one.')
    ] = None,
    streams_dir: StreamsDir = None,
) -> None:
    """Writes the progress report of the latest version: ready this week, slips, blocked, at risk, upcoming."""
    settings = _settings(streams_dir)
    with _errors():
        result = status_report(slug, settings=settings, now=clock.now(), baseline=baseline)
    s = result.summary
    read = f" (Jira read on {s.snapshot_at})" if s.snapshot_at else ""
    console.print(f'[bold]{s.stream_name}[/bold] {s.version}{read}, week {s.week}, compared with "{s.baseline}"')
    console.print(
        f"  ready this week: {len(s.ready_this_week)}, slipped: {len(s.slipped)}, blocked or late: {len(s.blocked)}, "
        f"flagged: {len(s.flagged)}, suspended: {len(s.suspended)}, at risk: {len(s.at_risk)}, "
        f"ending soon: {len(s.upcoming)}"
    )
    stream = s.schedule[0] if s.schedule else None
    if stream is not None and stream.spi is not None:
        forecast = f", forecast end {stream.forecast_end}" if stream.forecast_end else ""
        console.print(f"  SPI {stream.spi:.2f}{forecast}; chronic slips: {len(s.chronic)}, critical: {len(s.critical)}")
    console.print(f"[bold]Check the report:[/bold] {result.latest}")
    console.print(f"  kept in the history: {result.path}")


@app.command("open")
def open_command(
    targets: Annotated[
        list[str] | None,
        typer.Argument(help="Streams (slug) or .gan files; every stream of the streams folder by default."),
    ] = None,
    streams_dir: StreamsDir = None,
) -> None:
    """Opens each Gantt in its own GanttProject instance, to look at several at the same time."""
    settings = _settings(streams_dir)
    with _errors():
        found = resolve_targets(StreamStore(settings.streams_dir), targets or [])
        launched = open_in_ganttproject(found, settings.ganttproject_app)
    for item in launched:
        todo = "" if item.opened else "  → in the new window: Project → Open this file"
        console.print(f"  [bold]{item.target.label}[/bold]: {item.target.path}{todo}")
    console.print(f"{len(launched)} GanttProject instances started.")
    console.print("One instance per file; after a pull, reopen the file in its instance (Project → Open).")


@app.command("view")
def view(
    targets: Annotated[
        list[str] | None,
        typer.Argument(
            help="Streams (slug) or .gan files, or one folder: its .gan files, without pull or push. "
            "Every stream of the streams folder by default."
        ),
    ] = None,
    port: Annotated[
        int | None,
        typer.Option(help="Local port of the viewer (127.0.0.1 only); the first free one from 8765 by default."),
    ] = None,
    browser: Annotated[bool, typer.Option("--browser/--no-browser", help="Open the page in the browser.")] = True,
    streams_dir: StreamsDir = None,
) -> None:
    """Shows the Gantts in the browser, one tab each, refreshed as soon as a file is saved; PULL and PUSH buttons.

    Next to the viewers already running, never touching them: one that already shows the same files is opened."""
    import webbrowser

    from jira_gantt.viewer import discovery
    from jira_gantt.viewer.server import PushPlan, RunOutput, Viewer, make_server, serve

    args = targets or []
    folder = Path(args[0]) if len(args) == 1 and Path(args[0]).is_dir() else None
    if folder is None and any(Path(arg).is_dir() for arg in args):
        _fail("a folder is shown alone: `jira-by-ganttproject view <folder>`")
    try:
        settings = _with_streams_dir(load_settings(), streams_dir)
        missing: ConfigError | None = None
    except ConfigError as exc:  # looking needs no Jira: only PULL and PUSH do, and they say so
        settings, missing = _with_streams_dir(Settings(jira_url=""), streams_dir), exc

    def connect() -> JiraClient:
        if missing is not None:
            raise missing
        return open_client(settings)

    store = StreamStore(settings.streams_dir)
    with _errors():
        found = resolve_folder(store, folder) if folder else resolve_targets(store, args)

    if port is None:
        running = discovery.running_viewers()
        same = discovery.showing(running, folder, [target.path for target in found])
        if same is not None:
            console.print(f"Already shown by the viewer on {same.url} (process {same.pid}): opened there.")
            if browser:
                webbrowser.open(same.url)
            return
        for info in running:
            console.print(f"  viewer running on {info.url}: {info.folder or 'streams and files'}")
        port = discovery.free_port()
        if port is None:
            _fail(f"no free port from {discovery.PORTS.start} to {discovery.PORTS.stop - 1}: use --port")

    def pull_from_browser(slug: str, merge: bool) -> str:
        with connect() as client:
            result = pull_stream(slug, client=client, settings=settings, now=clock.now(), merge=merge)
        console.print(f"[bold]{result.definition.name}[/bold]: {result.summary.version} (pull from the browser)")
        console.print(f"  [bold]Check the report:[/bold] {result.latest_report}")
        return _captured(lambda out: _print_pull(result, out))

    def preview_from_browser(slug: str) -> PushPlan:
        with connect() as client:
            preview = preview_push(slug, client=client, settings=settings, today=clock.now().date())
        output = _captured(lambda out: _print_push_preview(preview, out))
        return PushPlan(output, len(preview.issues), preview.attention_points, preview)

    def push_from_browser(preview: object) -> RunOutput:
        assert isinstance(preview, PushPreview)  # noqa: S101 - handed back by the viewer as it was made
        with connect() as client:
            result = apply_push(preview, client=client, settings=settings, now=clock.now())
        console.print(f"[bold]{preview.slug}[/bold]: push from the browser, written {len(result.written)}")
        console.print(f"  [bold]Check the push log:[/bold] {result.latest_log}")
        return RunOutput(_captured(lambda out: _print_push_result(result, out)), ok=not result.failed)

    jira = folder is None  # the files of a folder are never pulled or pushed

    def edit_from_browser(target: Target) -> None:
        open_in_ganttproject([target], settings.ganttproject_app)
        console.print(f"[bold]{target.label}[/bold]: opened in GanttProject from the browser")

    viewer = Viewer(
        found,
        store,
        pull=pull_from_browser if jira else None,
        today=clock.today,
        push_preview=preview_from_browser if jira else None,
        push_apply=push_from_browser if jira else None,
        edit=edit_from_browser,
        open_files=open_files,
        now=clock.now,
        folder=folder,
    )
    try:
        server = make_server(viewer, port)
    except OSError as exc:
        console.print(f"[red]Error:[/red] port {port} not available ({exc.strerror}): use --port")
        raise typer.Exit(1) from exc
    url = f"http://127.0.0.1:{server.server_port}/"
    for target in found:
        console.print(f"  [bold]{target.label}[/bold]: {target.path}")
    shown = f" (files of {folder}: no pull or push)" if folder else ""
    console.print(f"Viewer on {url}{shown} — the tabs refresh when a file is saved. Ctrl+C to stop.")
    if browser:
        webbrowser.open(url)
    try:
        serve(viewer, server)
    except KeyboardInterrupt:
        console.print("Viewer stopped.")


@app.command("versions")
def versions(slug: Annotated[str, typer.Argument(help="Stream identifier.")], streams_dir: StreamsDir = None) -> None:
    """Lists the versions of a stream: date, origin, tasks, baselines and pushes to Jira."""
    settings = _settings(streams_dir)
    with _errors():
        infos = list_versions(StreamStore(settings.streams_dir), slug)
    for info in infos:
        origin = f"{info.origin} of {info.source}" if info.source else info.origin
        pushed = ", ".join(f"{at:%Y-%m-%d %H:%M}" for at in info.pushed) or "never"
        console.print(
            f"[bold]{info.label}[/bold] {info.day.isoformat()}  {origin:<16} tasks: {info.tasks:<4} pushed: {pushed}"
        )
        if info.baselines:
            console.print(f"     baselines: {', '.join(info.baselines)}")


@app.command("rollback")
def rollback_version(
    slug: Annotated[str, typer.Argument(help="Stream identifier.")],
    version: Annotated[str, typer.Argument(help="Version to go back to, e.g. v003.")],
    streams_dir: StreamsDir = None,
) -> None:
    """Adds a new version identical to an older one: nothing is deleted."""
    settings = _settings(streams_dir)
    with _errors():
        result = rollback(StreamStore(settings.streams_dir), slug, version, clock.now())
    console.print(f"{result.version.label} created as a copy of {version}: {result.version.gan}")
    _latest(result.latest, result.latest_warning)


def _latest(link: Path, warning: str | None, out: Console = console) -> None:
    if warning:
        out.print(f"  [yellow]warning:[/yellow] {warning}")
    else:
        out.print(f"  open in GanttProject: {link} (reopen it after every pull)")


def _attention(
    red: list[tuple[str, str, str]],
    at_risk: list[tuple[str, str, list[str]]],
    report: Path | None,
    out: Console = console,
    flagged: list[tuple[str, str, str]] | None = None,
) -> None:
    """The issues to check (blocked or late, then flagged) and those at risk, then the report that explains them."""
    flagged = flagged or []
    out.print()
    if red:
        out.print(f"[bold red]To check: blocked or late ({len(red)})[/bold red]")
        for status, key, name in red[:SHOWN]:
            out.print(f"  [red]{status}[/red]  {key} — {escape(name)}")
        _more(len(red), out)
    if flagged:
        out.print(f"[bold magenta]Flagged ({len(flagged)})[/bold magenta]")
        for key, name, line in flagged[:SHOWN]:
            out.print(f"  {key} — {escape(name)}: [magenta]{escape(line)}[/magenta]")
        _more(len(flagged), out)
    if at_risk:
        out.print(f"[bold yellow]At risk ({len(at_risk)})[/bold yellow]")
        for key, name, reasons in at_risk[:SHOWN]:
            out.print(f"  {key} — {escape(name)}: [yellow]{escape('; '.join(reasons))}[/yellow]")
        _more(len(at_risk), out)
    if not red and not at_risk and not flagged:
        out.print("[green]No issue blocked, late, flagged or at risk.[/green]")
    if report is not None:
        out.print(f"[bold]Check the report:[/bold] {report}")


def _more(count: int, out: Console = console) -> None:
    if count > SHOWN:
        out.print(f"  … and {count - SHOWN} more, listed in the report")


def _captured(write: Callable[[Console], None]) -> str:
    """What a command prints, as plain text: the browser viewer shows the same output as the terminal."""
    out = Console(record=True, file=io.StringIO(), width=120, soft_wrap=True)
    write(out)
    return out.export_text()


def _keys(values: list[str] | None) -> list[str]:
    return [key for value in values or [] for key in value.split(",")]


def _parse_date(value: str | None) -> date | None:
    if value is None:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise StreamError(f"invalid date: {value!r} (format YYYY-MM-DD)") from exc
