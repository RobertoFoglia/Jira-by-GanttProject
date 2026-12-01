"""Finding the viewers already running, and `jira-gantt view` starting next to them without touching them."""

import shutil
import socket
from pathlib import Path

import pytest
from typer.testing import CliRunner

from jira_gantt.cli import app
from jira_gantt.services.streams import StreamStore
from jira_gantt.viewer import discovery, server
from jira_gantt.viewer.discovery import ViewerInfo, free_port, running_viewers, showing
from jira_gantt.viewer.server import Viewer

runner = CliRunner()


def test_a_running_viewer_is_found_and_its_port_is_busy(folder_viewer: Viewer) -> None:
    with socket.socket() as silent:  # something else listening, which never answers
        silent.bind(("127.0.0.1", 0))
        silent.listen()
        other = silent.getsockname()[1]
        [found] = running_viewers([other, folder_viewer.port])
    assert found.port == folder_viewer.port and found.folder == folder_viewer.folder.resolve()  # type: ignore[union-attr]
    assert len(found.files) == 2
    assert showing([found], folder_viewer.folder, []) == found
    assert showing([found], Path("/elsewhere"), []) is None
    assert showing([found], None, sorted(found.files)) is None  # a folder viewer never stands for streams
    assert free_port([folder_viewer.port]) is None


def test_a_stream_viewer_stands_for_the_same_files_only() -> None:
    info = ViewerInfo(8765, 1, None, frozenset({Path("/s/a.gan").resolve()}))
    assert showing([info], None, [Path("/s/a.gan")]) == info
    assert showing([info], None, [Path("/s/a.gan"), Path("/s/b.gan")]) is None


@pytest.fixture
def plans(store: StreamStore, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A folder of .gan files, and a working directory without .env: the files of a folder need no Jira."""
    folder = tmp_path / "plans"
    folder.mkdir()
    shutil.copyfile(store.latest("digital-signature").gan, folder / "a.gan")
    monkeypatch.delenv("JIRA_GANTT_JIRA_URL", raising=False)
    monkeypatch.chdir(folder)
    served: list[Viewer] = []
    monkeypatch.setattr(server, "serve", lambda viewer, http: (served.append(viewer), http.server_close()))
    monkeypatch.setattr(discovery, "free_port", lambda ports=discovery.PORTS: 0)
    return folder


def test_view_of_a_folder_needs_no_jira(plans: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(discovery, "running_viewers", lambda ports=discovery.PORTS: [])
    result = runner.invoke(app, ["view", str(plans), "--no-browser"])
    assert result.exit_code == 0, result.output
    assert "a.gan" in result.output and "no pull or push" in result.output


def test_view_points_at_the_viewer_already_showing_the_folder(plans: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    running = [ViewerInfo(8770, 42, plans.resolve(), frozenset())]
    monkeypatch.setattr(discovery, "running_viewers", lambda ports=discovery.PORTS: running)
    result = runner.invoke(app, ["view", str(plans), "--no-browser"])
    assert result.exit_code == 0, result.output
    assert "Already shown by the viewer on http://127.0.0.1:8770/ (process 42)" in result.output
    assert "Viewer on" not in result.output  # no second viewer


def test_view_starts_next_to_another_viewer(plans: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    running = [ViewerInfo(8765, 42, None, frozenset())]
    monkeypatch.setattr(discovery, "running_viewers", lambda ports=discovery.PORTS: running)
    result = runner.invoke(app, ["view", str(plans), "--no-browser"])
    assert result.exit_code == 0, result.output
    assert "viewer running on http://127.0.0.1:8765/: streams and files" in result.output
    assert "Viewer on http://127.0.0.1:" in result.output


def test_a_folder_is_shown_alone(plans: Path) -> None:
    result = runner.invoke(app, ["view", str(plans), "digital-signature", "--no-browser"])
    assert result.exit_code == 1 and "a folder is shown alone" in result.output


def test_view_of_streams_needs_no_jira(plans: Path, store: StreamStore, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(discovery, "running_viewers", lambda ports=discovery.PORTS: [])
    result = runner.invoke(app, ["view", "--streams-dir", str(store.root), "--no-browser"])
    assert result.exit_code == 0, result.output  # PULL and PUSH ask for the Jira URL when pressed
    assert "digital-signature" in result.output and "Viewer on" in result.output
