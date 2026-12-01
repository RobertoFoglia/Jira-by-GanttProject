"""The viewers already running on this machine, found by asking `GET /api/info` on the ports of the range.

Nothing is written and the running viewers are not touched: a GET on each port, and a bind closed at once to find a
free one. So `jira-by-ganttproject view` starts next to the others, or points at the one that already shows the same
files.
"""

import http.client
import json
import socket
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from jira_gantt.viewer.server import APP

PORTS = range(8765, 8785)
PROBE_TIMEOUT_S = 0.3


@dataclass(frozen=True)
class ViewerInfo:
    port: int
    pid: int
    folder: Path | None  # the folder shown, None for streams and files
    files: frozenset[Path]  # resolved

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}/"


def running_viewers(ports: Iterable[int] = PORTS) -> list[ViewerInfo]:
    found: list[ViewerInfo] = []
    for port in ports:
        info = _probe(port)
        if info is not None:
            found.append(info)
    return found


def free_port(ports: Iterable[int] = PORTS) -> int | None:
    for port in ports:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            try:
                probe.bind(("127.0.0.1", port))
            except OSError:
                continue
            return port
    return None


def showing(viewers: list[ViewerInfo], folder: Path | None, files: list[Path]) -> ViewerInfo | None:
    """The running viewer that already shows this folder, or exactly these files."""
    wanted = frozenset(path.resolve() for path in files)
    for info in viewers:
        if folder is not None and info.folder == folder.resolve():
            return info
        if folder is None and info.folder is None and info.files == wanted:
            return info
    return None


def _probe(port: int) -> ViewerInfo | None:
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=PROBE_TIMEOUT_S)
    try:
        connection.request("GET", "/api/info", headers={"Host": f"127.0.0.1:{port}"})
        response = connection.getresponse()
        if response.status != 200:
            return None
        data = json.loads(response.read())
    except (OSError, http.client.HTTPException, ValueError):
        return None
    finally:
        connection.close()
    if not isinstance(data, dict) or data.get("app") != APP:
        return None
    folder = data.get("folder")
    return ViewerInfo(
        port=port,
        pid=int(data.get("pid", 0)),
        folder=Path(folder) if folder else None,
        files=frozenset(Path(path) for path in data.get("files", [])),
    )
