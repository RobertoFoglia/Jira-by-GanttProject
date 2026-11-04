"""The browser viewer: a local server (127.0.0.1 only) that shows `.gan` files, one tab each. No logic here.

- A watcher thread follows every file (the resolved link and its modification time) and tells the open pages at
  once, through Server-Sent Events (`/api/events`): a save in GanttProject or a pull refreshes the tab.
- Moving, resizing, showing or hiding columns (`POST /api/gantts/<i>/columns`) saves the task table into the latest
  version, as GanttProject does, only if the file did not change since the page read it.
- The PULL button (`POST /api/gantts/<i>/pull`) runs the same pull as the CLI; the EDIT button
  (`POST /api/gantts/<i>/edit`) opens the file in a new GanttProject instance, never an older version. The push is
  never available here. Every POST needs the session token of the page and a local Host/Origin, so another web page
  cannot trigger it.
"""

import json
import re
import secrets
import socketserver
import threading
from collections.abc import Callable
from dataclasses import asdict
from datetime import date, datetime
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import resources
from pathlib import Path
from typing import Any

from lxml import etree

from jira_gantt.config import ConfigError
from jira_gantt.gan import GanValidationError
from jira_gantt.jira.errors import JiraError
from jira_gantt.services.pull import PullResult, UnexportedChangesError
from jira_gantt.services.streams import StreamError, StreamStore
from jira_gantt.services.table_layout import StaleFileError, save_columns
from jira_gantt.services.targets import Target, resolve_targets
from jira_gantt.services.view import gantt_view, revision

WATCH_INTERVAL_S = 0.25
_STATIC = re.compile(r"^(viewer\.css|js/[a-z]+\.js)$")  # the only files served from resources/viewer/
_CONTENT_TYPES = {".css": "text/css; charset=utf-8", ".js": "text/javascript; charset=utf-8"}
KEEPALIVE_S = 15.0

PullFunction = Callable[[str, bool], PullResult]  # (slug, merge) → result
EditFunction = Callable[[Target], object]  # opens the file in GanttProject


class Viewer:
    """The state shared by the requests: the tabs, the watched revisions, the pull lock."""

    def __init__(
        self,
        targets: list[Target],
        store: StreamStore,
        *,
        pull: PullFunction,
        today: Callable[[], date],
        on_pull: Callable[[PullResult], None] | None = None,
        edit: EditFunction | None = None,
        now: Callable[[], datetime] = datetime.now,
        interval: float = WATCH_INTERVAL_S,
    ) -> None:
        self.targets = list(targets)
        self.store = store
        self.pull_function = pull
        self.today = today
        self.on_pull = on_pull
        self.edit_function = edit
        self.now = now
        self.edited: dict[Path, datetime] = {}  # files opened in GanttProject from this page, and when
        self.interval = interval
        self.token = secrets.token_urlsafe(24)
        self.revisions = [revision(target) for target in self.targets]
        self.changed = threading.Condition()
        self.stopped = threading.Event()
        self.pulling = threading.Lock()
        self.port = 0  # set by make_server, once bound

    def target(self, index: int) -> Target:
        """The tab's target, with the version label refreshed for streams (a pull moves the link)."""
        target = self.targets[index]
        if target.slug is not None:
            try:
                target = resolve_targets(self.store, [target.slug])[0]
            except StreamError:
                return target
            self.targets[index] = target
        return target

    def watch(self) -> None:
        """Until stopped: a revision that changed and then stayed the same for one tick (a save completed) is
        published to the waiting pages."""
        seen = list(self.revisions)
        while not self.stopped.wait(self.interval):
            now = [revision(target) for target in self.targets]
            stable = [i for i, value in enumerate(now) if value == seen[i] and value and value != self.revisions[i]]
            seen = now
            if stable:
                with self.changed:
                    for i in stable:
                        self.revisions[i] = now[i]
                    self.changed.notify_all()

    def wait_change(self, known: list[str], timeout: float) -> list[str]:
        with self.changed:
            self.changed.wait_for(lambda: self.revisions != known or self.stopped.is_set(), timeout)
            return list(self.revisions)

    def stop(self) -> None:
        self.stopped.set()
        with self.changed:
            self.changed.notify_all()


class _LocalServer(ThreadingHTTPServer):
    request_queue_size = 64  # a page opens many connections at once (modules, stylesheet, live events)

    def server_bind(self) -> None:
        """As `HTTPServer.server_bind`, without its reverse DNS lookup (`getfqdn`), which can take seconds."""
        socketserver.TCPServer.server_bind(self)
        self.server_name = "127.0.0.1"
        self.server_port = self.server_address[1]


def make_server(viewer: Viewer, port: int) -> ThreadingHTTPServer:
    server = _LocalServer(("127.0.0.1", port), _handler(viewer))
    server.daemon_threads = True
    viewer.port = server.server_port
    return server


def serve(viewer: Viewer, server: ThreadingHTTPServer) -> None:
    """Runs the watcher and the server until interrupted (Ctrl+C) or `server.shutdown()`."""
    watcher = threading.Thread(target=viewer.watch, name="gan-watcher", daemon=True)
    watcher.start()
    try:
        server.serve_forever()
    finally:
        viewer.stop()
        server.server_close()


def _page(token: str) -> bytes:
    html = resources.files("jira_gantt").joinpath("resources/viewer/index.html").read_text(encoding="utf-8")
    return html.replace("__VIEWER_TOKEN__", token).encode("utf-8")


def _static(path: str) -> bytes | None:
    """A stylesheet or a script module of the page, or None for any other path."""
    if not _STATIC.match(path):
        return None
    resource = resources.files("jira_gantt").joinpath("resources/viewer", *path.split("/"))
    return resource.read_bytes() if resource.is_file() else None


def _handler(viewer: Viewer) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        server_version = "jira-gantt-viewer"

        def log_message(self, format: str, *args: Any) -> None:
            pass  # quiet: the CLI prints the pulls

        # -- checks ------------------------------------------------------------------------------------------

        def _local(self) -> bool:
            port = viewer.port
            allowed = {f"127.0.0.1:{port}", f"localhost:{port}"}
            origin = self.headers.get("Origin")
            if origin is not None and origin.removeprefix("http://") not in allowed:
                return False
            return self.headers.get("Host", "") in allowed

        def _index(self, text: str) -> int | None:
            return int(text) if text.isdigit() and int(text) < len(viewer.targets) else None

        # -- answers -----------------------------------------------------------------------------------------

        def _send(self, status: HTTPStatus, body: bytes, content_type: str) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, status: HTTPStatus, data: object) -> None:
            self._send(status, json.dumps(data, default=str).encode("utf-8"), "application/json")

        def _error(self, status: HTTPStatus, message: str, **extra: object) -> None:
            self._json(status, {"error": message, **extra})

        # -- routes ------------------------------------------------------------------------------------------

        def do_GET(self) -> None:
            if not self._local():
                return self._error(HTTPStatus.FORBIDDEN, "local requests only")
            parts = self.path.split("?")[0].strip("/").split("/")
            if parts == [""]:
                return self._send(HTTPStatus.OK, _page(viewer.token), "text/html; charset=utf-8")
            if parts == ["api", "gantts"]:
                return self._json(HTTPStatus.OK, [_tab(i, viewer.target(i)) for i in range(len(viewer.targets))])
            if parts == ["api", "events"]:
                return self._events()
            if parts[0] == "static" and (content := _static("/".join(parts[1:]))) is not None:
                suffix = "." + parts[-1].rsplit(".", 1)[-1]
                return self._send(HTTPStatus.OK, content, _CONTENT_TYPES[suffix])
            if len(parts) == 3 and parts[:2] == ["api", "gantts"] and (index := self._index(parts[2])) is not None:
                return self._view(index)
            return self._error(HTTPStatus.NOT_FOUND, "not found")

        def do_POST(self) -> None:
            if not self._local() or not secrets.compare_digest(self.headers.get("X-Viewer-Token", ""), viewer.token):
                return self._error(HTTPStatus.FORBIDDEN, "missing or wrong viewer token")
            parts = self.path.strip("/").split("/")
            index = self._index(parts[2]) if len(parts) == 4 and parts[:2] == ["api", "gantts"] else None
            if index is None or parts[3] not in ("pull", "edit", "columns"):
                return self._error(HTTPStatus.NOT_FOUND, "not found")
            length = int(self.headers.get("Content-Length") or 0)
            try:
                body = json.loads(self.rfile.read(length) or b"{}")
            except json.JSONDecodeError:
                return self._error(HTTPStatus.BAD_REQUEST, "invalid JSON")
            if parts[3] == "edit":
                return self._edit(index, bool(body.get("again", False)))
            if parts[3] == "columns":
                return self._columns(index, body)
            self._pull(index, bool(body.get("merge", False)))

        def _columns(self, index: int, body: dict[str, Any]) -> None:
            """The task table of the latest version, as the page shows it: visible columns in order, with widths."""
            target = viewer.target(index)
            try:
                layout = [(str(c["id"]), int(c["width"])) for c in body.get("columns", [])]
                saved = save_columns(target, str(body.get("revision", "")), layout)
            except (KeyError, TypeError, ValueError):
                return self._error(HTTPStatus.BAD_REQUEST, "invalid columns: [{id, width}] expected")
            except StaleFileError as exc:
                return self._error(HTTPStatus.CONFLICT, str(exc))
            except (StreamError, GanValidationError) as exc:
                return self._error(HTTPStatus.BAD_REQUEST, str(exc))
            opened = target.path.resolve() in viewer.edited
            self._json(HTTPStatus.OK, {"file": saved.file, "revision": saved.revision, "open_in_ganttproject": opened})

        def _edit(self, index: int, again: bool) -> None:
            target = viewer.target(index)
            if viewer.edit_function is None:
                return self._error(HTTPStatus.NOT_IMPLEMENTED, "opening GanttProject is not available here")
            if not target.editable:
                return self._error(HTTPStatus.BAD_REQUEST, "an older version: older versions are never changed")
            resolved = target.path.resolve()
            started = viewer.edited.get(resolved)
            if started is not None and not again:
                return self._error(
                    HTTPStatus.CONFLICT,
                    f"GanttProject was already started on this file at {started:%H:%M}",
                    started_at=f"{started:%H:%M}",
                    can_repeat=True,
                )
            try:
                viewer.edit_function(target)
            except StreamError as exc:
                return self._error(HTTPStatus.BAD_GATEWAY, str(exc))
            viewer.edited[resolved] = viewer.now()
            self._json(HTTPStatus.OK, {"file": str(target.path)})

        def _view(self, index: int) -> None:
            try:
                view = gantt_view(viewer.target(index), viewer.today())
            except (OSError, ValueError, etree.XMLSyntaxError) as exc:  # e.g. GanttProject is still writing it
                return self._error(HTTPStatus.SERVICE_UNAVAILABLE, f"the file cannot be read right now: {exc}")
            self._send(HTTPStatus.OK, view.model_dump_json().encode("utf-8"), "application/json")

        def _events(self) -> None:
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            known = list(viewer.revisions)
            try:
                self.wfile.write(b": connected\n\n")
                self.wfile.flush()
                while not viewer.stopped.is_set():
                    current = viewer.wait_change(known, KEEPALIVE_S)
                    changed = [i for i, value in enumerate(current) if value != known[i]]
                    for i in changed:
                        data = json.dumps({"index": i, "revision": current[i]})
                        self.wfile.write(f"event: change\ndata: {data}\n\n".encode())
                    if not changed:
                        self.wfile.write(b": keep-alive\n\n")
                    self.wfile.flush()
                    known = current
            except (BrokenPipeError, ConnectionResetError):
                pass  # the page was closed

        def _pull(self, index: int, merge: bool) -> None:
            target = viewer.target(index)
            if target.slug is None:
                return self._error(HTTPStatus.BAD_REQUEST, "this tab is a file, not a stream: nothing to pull")
            if not viewer.pulling.acquire(blocking=False):
                return self._error(HTTPStatus.CONFLICT, "a pull is already running")
            try:
                result = viewer.pull_function(target.slug, merge)
            except UnexportedChangesError as exc:
                changes = [change.describe() for change in exc.changes]
                return self._error(HTTPStatus.CONFLICT, str(exc), changes=changes, can_merge=True)
            except (ConfigError, JiraError, StreamError, GanValidationError) as exc:
                return self._error(HTTPStatus.BAD_GATEWAY, str(exc))
            finally:
                viewer.pulling.release()
            if viewer.on_pull is not None:
                viewer.on_pull(result)
            self._json(
                HTTPStatus.OK,
                {
                    "summary": asdict(result.summary),
                    "gan": str(result.gan.gan),
                    "report": str(result.latest_report),
                    "warning": result.latest_warning,
                },
            )

    return Handler


def _tab(index: int, target: Target) -> dict[str, object]:
    return {
        "index": index,
        "label": target.label,
        "slug": target.slug,
        "version": target.version,
        "file": str(target.path),
        "can_pull": target.slug is not None,
        "editable": target.editable,
    }
