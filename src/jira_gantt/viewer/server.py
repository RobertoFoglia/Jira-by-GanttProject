"""The browser viewer: a local server (127.0.0.1 only) that shows `.gan` files, one tab each. No logic here.

- A watcher thread follows every file (the resolved link and its modification time) and tells the open pages at
  once, through Server-Sent Events (`/api/events`): a save in GanttProject or a pull refreshes the tab.
- Moving, resizing, showing or hiding columns (`POST /api/gantts/<i>/columns`) saves the task table into the latest
  version, as GanttProject does, only if the file did not change since the page read it. So does the × of a baseline
  in the Baselines menu (`POST /api/gantts/<i>/delete-baseline`, `{"revision", "name"}`): the baseline leaves the
  latest version, never "Stream created".
- The PULL button (`POST /api/gantts/<i>/pull`) runs the same pull as the CLI; the PUSH button
  (`POST /api/gantts/<i>/push`) the same push, in two steps: the preview (`{"apply": false}`, nothing written), then,
  after the user's confirmation on the page, the writing of that same preview (`{"apply": true}`), refused if the file
  changed in between. Both answer with the output the CLI prints, shown on the page. The EDIT button
  (`POST /api/gantts/<i>/edit`) opens the file in a new GanttProject instance, never an older version, and asks first
  only if a running instance already has it open. Every POST
  needs the session token of the page and a local Host/Origin, so another web page cannot trigger it.
- The global tab (`GET /api/gantts/all`) shows every tab together (`services/global_view.py`). The OPEN button lists
  the streams (`GET /api/streams`) and adds one as a new tab (`POST /api/open`, `{"slug"}`); the × of a tab closes
  it (`POST /api/gantts/<i>/close`, never the last one). A closed tab keeps its index, so the others never move, and
  Open shows it again. The pages are told through the live events, as for a change.
- On a folder (`jira-by-ganttproject view <folder>`) the tabs are its `.gan` files, never pulled or pushed: a file
  that appears in the folder becomes a tab by itself, and OPEN lists the files of the folder instead of the streams.
- `GET /api/info` says who this viewer is (port, process, folder, files shown), so a new viewer finds the ones
  already running (`viewer/discovery.py`) and starts next to them without touching them.
"""

import json
import os
import re
import secrets
import socketserver
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import resources
from pathlib import Path
from typing import Any

from lxml import etree

from jira_gantt import __version__
from jira_gantt.config import ConfigError
from jira_gantt.gan import GanValidationError
from jira_gantt.jira.errors import JiraError
from jira_gantt.models.workflow import Workflow
from jira_gantt.services.baseline_delete import delete_baseline
from jira_gantt.services.global_view import global_view
from jira_gantt.services.pull import UnexportedChangesError
from jira_gantt.services.streams import StreamError, StreamStore
from jira_gantt.services.table_layout import StaleFileError, save_columns
from jira_gantt.services.targets import Target, resolve_folder, resolve_targets
from jira_gantt.services.view import gantt_view, revision

APP = "jira-gantt-viewer"  # the name a viewer gives in /api/info
WATCH_INTERVAL_S = 0.25
_ACTIONS = ("pull", "push", "edit", "columns", "delete-baseline", "close")  # POST /api/gantts/<i>/<action>
_STATIC = re.compile(r"^(viewer\.css|js/[a-z]+\.js)$")  # the only files served from resources/viewer/
_CONTENT_TYPES = {".css": "text/css; charset=utf-8", ".js": "text/javascript; charset=utf-8"}
KEEPALIVE_S = 15.0


@dataclass(frozen=True)
class PushPlan:
    """A push preview: what the CLI prints, the issues it would write, the points of attention, and the preview
    itself, handed back unchanged to apply it."""

    output: str
    issues: int
    points: int
    preview: object


@dataclass(frozen=True)
class RunOutput:
    output: str  # what the CLI prints
    ok: bool = True


PullFunction = Callable[[str, bool], str]  # (slug, merge) → the output of the pull
PushPreviewFunction = Callable[[str], PushPlan]  # slug → the preview, nothing written
PushApplyFunction = Callable[[object], RunOutput]  # a preview → the output of the push
EditFunction = Callable[[Target], object]  # opens the file in GanttProject
OpenFilesFunction = Callable[[], set[Path]]  # the files open in GanttProject right now, resolved
PREVIEW_TTL_S = 15 * 60  # an older preview must be made again before writing


class Viewer:
    """The state shared by the requests: the tabs, the watched revisions, the pull lock."""

    def __init__(
        self,
        targets: list[Target],
        store: StreamStore,
        *,
        pull: PullFunction | None = None,
        today: Callable[[], date],
        push_preview: PushPreviewFunction | None = None,
        push_apply: PushApplyFunction | None = None,
        edit: EditFunction | None = None,
        open_files: OpenFilesFunction = set,
        now: Callable[[], datetime] = datetime.now,
        interval: float = WATCH_INTERVAL_S,
        folder: Path | None = None,
    ) -> None:
        self.targets = list(targets)
        self.store = store
        self.pull_function = pull
        self.today = today
        self.push_preview = push_preview
        self.push_apply = push_apply
        self.previews: dict[int, tuple[str, datetime, PushPlan]] = {}  # tab → (revision, when, preview)
        self.edit_function = edit
        self.now = now
        self.open_files = open_files
        self.interval = interval
        self.token = secrets.token_urlsafe(24)
        self.revisions = [revision(target) for target in self.targets]
        self.closed: set[int] = set()  # tabs closed in the page: their index stays, nothing is watched
        self.changed = threading.Condition()
        self.stopped = threading.Event()
        self.busy = threading.Lock()  # one pull or push at a time
        self.port = 0  # set by make_server, once bound
        self.folder = folder  # the folder whose .gan files are the tabs, or None for streams and files
        self.started = now()
        self.appearing: dict[Path, str] = {}  # files new in the folder → their revision at the last tick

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

    def workflow(self, target: Target) -> Workflow | None:
        if target.slug is None:
            return None
        try:
            return self.store.load(target.slug).workflow
        except (StreamError, OSError, ValueError):
            return None

    def add(self, target: Target) -> int:
        """A new tab, at the end: the waiting pages are told at once."""
        with self.changed:
            self.revisions.append(revision(target))
            self.targets.append(target)
            self.changed.notify_all()
            return len(self.targets) - 1

    def shown(self) -> list[int]:
        return [i for i in range(len(self.targets)) if i not in self.closed]

    def close(self, index: int) -> None:
        with self.changed:
            self.closed.add(index)
            self.previews.pop(index, None)
            self.revisions[index] = ""  # a change: the pages reload their tabs
            self.changed.notify_all()

    def reopen(self, index: int) -> None:
        with self.changed:
            self.closed.discard(index)
            self.revisions[index] = revision(self.targets[index])
            self.changed.notify_all()

    def known(self, path: Path) -> int | None:
        """The tab of a file, closed or not."""
        resolved = path.resolve()
        return next((i for i, t in enumerate(self.targets) if t.path.resolve() == resolved), None)

    def folder_files(self) -> list[Target]:
        if self.folder is None:
            return []
        try:
            return resolve_folder(self.store, self.folder)
        except StreamError:  # the folder is gone or empty right now
            return []

    def scan_folder(self) -> list[int]:
        """Files new in the folder become tabs, once complete: the same revision on two ticks, as for a save."""
        appearing: dict[Path, str] = {}
        added: list[int] = []
        for target in self.folder_files():
            resolved = target.path.resolve()
            if self.known(resolved) is not None:
                continue
            value = revision(target)
            if value and self.appearing.get(resolved) == value:
                added.append(self.add(target))
            else:
                appearing[resolved] = value
        self.appearing = appearing
        return added

    def watch(self) -> None:
        """Until stopped: a revision that changed and then stayed the same for one tick (a save completed) is
        published to the waiting pages; on a folder, a new file becomes a tab."""
        seen = list(self.revisions)
        while not self.stopped.wait(self.interval):
            self.scan_folder()
            now = [revision(target) for target in list(self.targets)]
            seen += [""] * (len(now) - len(seen))  # a tab added in the meantime
            stable = [
                i
                for i, value in enumerate(now)
                if value == seen[i]
                and value
                and i < len(self.revisions)
                and value != self.revisions[i]
                and i not in self.closed
            ]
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
            index = int(text) if text.isdigit() else -1
            return index if 0 <= index < len(viewer.targets) and index not in viewer.closed else None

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
                return self._json(HTTPStatus.OK, [_tab(i, viewer.target(i)) for i in viewer.shown()])
            if parts == ["api", "events"]:
                return self._events()
            if parts == ["api", "streams"]:
                return self._json(HTTPStatus.OK, self._files() if viewer.folder else self._streams())
            if parts == ["api", "info"]:
                return self._json(HTTPStatus.OK, _info(viewer))
            if parts == ["api", "gantts", "all"]:
                return self._global()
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
            opening = parts == ["api", "open"]
            if not opening and (index is None or parts[3] not in _ACTIONS):
                return self._error(HTTPStatus.NOT_FOUND, "not found")
            length = int(self.headers.get("Content-Length") or 0)
            try:
                body = json.loads(self.rfile.read(length) or b"{}")
            except json.JSONDecodeError:
                return self._error(HTTPStatus.BAD_REQUEST, "invalid JSON")
            if opening:
                return self._open(str(body.get("slug", "")).strip())
            assert index is not None  # noqa: S101 - checked above
            if parts[3] == "close":
                return self._close(index)
            if parts[3] == "edit":
                return self._edit(index, bool(body.get("again", False)))
            if parts[3] == "columns":
                return self._columns(index, body)
            if parts[3] == "delete-baseline":
                return self._delete_baseline(index, body)
            if parts[3] == "push":
                return self._push(index, bool(body.get("apply", False)))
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
            opened = target.path.resolve() in viewer.open_files()
            self._json(HTTPStatus.OK, {"file": saved.file, "revision": saved.revision, "open_in_ganttproject": opened})

        def _delete_baseline(self, index: int, body: dict[str, Any]) -> None:
            target = viewer.target(index)
            try:
                saved = delete_baseline(target, str(body.get("revision", "")), str(body.get("name", "")))
            except StaleFileError as exc:
                return self._error(HTTPStatus.CONFLICT, str(exc))
            except (StreamError, GanValidationError) as exc:
                return self._error(HTTPStatus.BAD_REQUEST, str(exc))
            opened = target.path.resolve() in viewer.open_files()
            self._json(HTTPStatus.OK, {"file": saved.file, "revision": saved.revision, "open_in_ganttproject": opened})

        def _edit(self, index: int, again: bool) -> None:
            target = viewer.target(index)
            if viewer.edit_function is None:
                return self._error(HTTPStatus.NOT_IMPLEMENTED, "opening GanttProject is not available here")
            if not target.editable:
                return self._error(HTTPStatus.BAD_REQUEST, "an older version: older versions are never changed")
            if not again and target.path.resolve() in viewer.open_files():  # an instance is running on it now
                return self._error(HTTPStatus.CONFLICT, "GanttProject is already open on this file", can_repeat=True)
            try:
                viewer.edit_function(target)
            except StreamError as exc:
                return self._error(HTTPStatus.BAD_GATEWAY, str(exc))
            self._json(HTTPStatus.OK, {"file": str(target.path)})

        def _streams(self) -> list[dict[str, object]]:
            """The streams with at least one version, and whether each is already a tab."""
            shown = {viewer.targets[i].slug for i in viewer.shown()}
            found: list[dict[str, object]] = []
            for slug in viewer.store.slugs():
                versions = viewer.store.versions(slug)
                if not versions:
                    continue
                try:
                    name = viewer.store.load(slug).name
                except (StreamError, OSError, ValueError):
                    name = slug
                found.append({"slug": slug, "name": name, "version": versions[-1].label, "open": slug in shown})
            return found

        def _files(self) -> list[dict[str, object]]:
            """On a folder: its .gan files, as the streams are listed, and whether each is already a tab."""
            shown = {viewer.targets[i].path.resolve() for i in viewer.shown()}
            return [
                {"slug": t.path.name, "name": t.path.name, "version": t.version, "open": t.path.resolve() in shown}
                for t in viewer.folder_files()
            ]

        def _open(self, slug: str) -> None:
            """A stream, or on a folder one of its files by name."""
            separators = "/" in slug or "\\" in slug  # a name, never a path (on Windows "\\" separates too)
            if not slug or separators or (viewer.folder is None) == slug.endswith(".gan"):
                return self._error(HTTPStatus.BAD_REQUEST, "a file of the folder expected" if viewer.folder
                                   else "a stream slug expected")  # fmt: skip
            try:
                arg = str(viewer.folder / slug) if viewer.folder else slug
                target = resolve_targets(viewer.store, [arg])[0]
            except StreamError as exc:
                return self._error(HTTPStatus.NOT_FOUND, str(exc))
            known = viewer.known(target.path)
            if known is None:
                return self._json(HTTPStatus.OK, {"index": viewer.add(target)})
            if known in viewer.closed:  # closed before: the same tab again
                viewer.reopen(known)
                return self._json(HTTPStatus.OK, {"index": known})
            self._error(HTTPStatus.CONFLICT, f"'{slug}' is already open", index=known)

        def _close(self, index: int) -> None:
            if len(viewer.shown()) <= 1:
                return self._error(HTTPStatus.CONFLICT, "the last tab stays open")
            viewer.close(index)
            self._json(HTTPStatus.OK, {"closed": index})

        def _global(self) -> None:
            try:
                views = []
                for index in viewer.shown():
                    target = viewer.target(index)
                    views.append(gantt_view(target, viewer.today(), viewer.workflow(target)))
                view = global_view(views)
            except (OSError, ValueError, etree.XMLSyntaxError) as exc:
                return self._error(HTTPStatus.SERVICE_UNAVAILABLE, f"a file cannot be read right now: {exc}")
            self._send(HTTPStatus.OK, view.model_dump_json().encode("utf-8"), "application/json")

        def _view(self, index: int) -> None:
            try:
                target = viewer.target(index)
                view = gantt_view(target, viewer.today(), viewer.workflow(target))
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
                    changed = [i for i, value in enumerate(current) if i >= len(known) or value != known[i]]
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
            if viewer.pull_function is None:
                return self._error(HTTPStatus.NOT_IMPLEMENTED, "the pull is not available here")
            if not viewer.busy.acquire(blocking=False):
                return self._error(HTTPStatus.CONFLICT, "a pull or a push is already running")
            try:
                output = viewer.pull_function(target.slug, merge)
            except UnexportedChangesError as exc:
                changes = [change.describe() for change in exc.changes]
                return self._error(HTTPStatus.CONFLICT, str(exc), changes=changes, can_merge=True)
            except (ConfigError, JiraError, StreamError, GanValidationError) as exc:
                return self._error(HTTPStatus.BAD_GATEWAY, str(exc))
            finally:
                viewer.busy.release()
            viewer.previews.clear()  # a new version: every preview is out of date
            self._json(HTTPStatus.OK, {"output": output})

        def _push(self, index: int, apply: bool) -> None:
            target = viewer.target(index)
            if viewer.push_preview is None or viewer.push_apply is None:
                return self._error(HTTPStatus.NOT_IMPLEMENTED, "the push is not available here")
            if target.slug is None or not target.editable:
                return self._error(HTTPStatus.BAD_REQUEST, "the push writes the latest version of a stream: open it")
            if apply:
                stored = viewer.previews.pop(index, None)
                if stored is None:
                    return self._error(HTTPStatus.CONFLICT, "no preview to apply: make the preview first")
                seen, at, plan = stored
                if revision(target) != seen:
                    return self._error(HTTPStatus.CONFLICT, "the file changed after the preview: make it again")
                if (viewer.now() - at).total_seconds() > PREVIEW_TTL_S:
                    return self._error(HTTPStatus.CONFLICT, "the preview is too old: make it again")
            if not viewer.busy.acquire(blocking=False):
                return self._error(HTTPStatus.CONFLICT, "a pull or a push is already running")
            try:
                if apply:
                    done = viewer.push_apply(plan.preview)
                    return self._json(HTTPStatus.OK, {"output": done.output, "ok": done.ok, "applied": True})
                seen = revision(target)
                plan = viewer.push_preview(target.slug)
            except (ConfigError, JiraError, StreamError, GanValidationError) as exc:
                return self._error(HTTPStatus.BAD_GATEWAY, str(exc))
            finally:
                viewer.busy.release()
            if plan.issues:
                viewer.previews[index] = (seen, viewer.now(), plan)
            self._json(HTTPStatus.OK, {"output": plan.output, "issues": plan.issues, "points": plan.points})

    return Handler


def _info(viewer: Viewer) -> dict[str, object]:
    """Who this viewer is: how a new one finds it, and whether it already shows what it was asked."""
    return {
        "app": APP,
        "version": __version__,
        "pid": os.getpid(),
        "port": viewer.port,
        "folder": str(viewer.folder.resolve()) if viewer.folder else None,
        "streams": str(viewer.store.root.resolve()),
        "files": sorted({str(viewer.targets[i].path.resolve()) for i in viewer.shown()}),
        "started": viewer.started.isoformat(timespec="seconds"),
    }


def _tab(index: int, target: Target) -> dict[str, object]:
    return {
        "index": index,
        "label": target.label,
        "slug": target.slug,
        "version": target.version,
        "file": str(target.path),
        "can_pull": target.slug is not None,
        "can_push": target.slug is not None and target.editable,
        "editable": target.editable,
    }
