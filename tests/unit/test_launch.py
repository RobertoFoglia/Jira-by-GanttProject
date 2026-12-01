from pathlib import Path
from typing import Any

import pytest

from jira_gantt.services import launch
from jira_gantt.services.launch import default_app, launch_command, open_files, open_in_ganttproject
from jira_gantt.services.streams import StreamError
from jira_gantt.services.targets import Target
from tests.conftest import requires_symlinks

TARGETS = [Target(Path("/s/a/a-latest.gan"), "v002", "a"), Target(Path("/s/b/b-latest.gan"), "v001", "b")]


@pytest.fixture
def app(tmp_path: Path) -> Path:
    path = tmp_path / "GanttProject.app"
    path.mkdir()
    return path


def test_one_instance_per_file_on_macos(app: Path) -> None:
    commands: list[list[str]] = []
    pauses: list[float] = []
    launched = open_in_ganttproject(
        TARGETS, app, run=lambda command, **_: commands.append(command), pause=pauses.append, platform="darwin"
    )
    assert commands == [
        ["open", "-n", "-a", str(app), "--args", str(Path("/s/a/a-latest.gan"))],
        ["open", "-n", "-a", str(app), "--args", str(Path("/s/b/b-latest.gan"))],
    ]
    assert len(pauses) == 1  # between the two instances only
    assert [item.target.slug for item in launched] == ["a", "b"]


@pytest.mark.parametrize(("platform", "detached"), [("linux", "start_new_session"), ("win32", "creationflags")])
def test_one_detached_process_per_file_on_linux_and_windows(app: Path, platform: str, detached: str) -> None:
    started: list[tuple[list[str], dict[str, Any]]] = []
    open_in_ganttproject(
        TARGETS,
        app,
        spawn=lambda command, **options: started.append((command, options)),
        pause=lambda _: None,
        platform=platform,
    )
    assert [command for command, _ in started] == [[str(app), str(target.path)] for target in TARGETS]
    assert all(detached in options for _, options in started)  # closing the terminal does not close GanttProject


def test_launch_command_without_a_file() -> None:
    assert launch_command(Path("/A.app"), None, "darwin") == ["open", "-n", "-a", str(Path("/A.app"))]
    assert launch_command(Path("/opt/gp"), None, "linux") == [str(Path("/opt/gp"))]


def test_missing_app(tmp_path: Path) -> None:
    with pytest.raises(StreamError, match="JIRA_GANTT_GANTTPROJECT_APP"):
        open_in_ganttproject([], tmp_path / "missing.app", platform="darwin")
    with pytest.raises(StreamError, match="GanttProject not found: set JIRA_GANTT_GANTTPROJECT_APP"):
        open_in_ganttproject([], None, platform="win32")  # not in the program folders of this test


def test_default_app_on_every_system(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert default_app("darwin") == Path("/Applications/GanttProject.app")
    programs = tmp_path / "Program Files"
    for version in ("GanttProject-3.2", "GanttProject-3.3"):
        (programs / version).mkdir(parents=True)
        (programs / version / "ganttproject.exe").write_text("")
    assert default_app("win32", {"ProgramFiles": str(programs)}) == programs / "GanttProject-3.3" / "ganttproject.exe"
    assert default_app("win32", {}) is None
    monkeypatch.setattr(launch.shutil, "which", {"ganttproject": "/usr/bin/ganttproject"}.get)
    assert default_app("linux") == Path("/usr/bin/ganttproject")


@requires_symlinks
def test_open_files_come_from_the_running_instances(tmp_path: Path) -> None:
    gan = tmp_path / "my stream" / "a-v002.gan"
    gan.parent.mkdir()
    gan.write_text("<project/>")
    (tmp_path / "my stream" / "a-latest.gan").symlink_to("a-v002.gan")
    other = tmp_path / "b.gan"
    commands = [
        ["/Applications/GanttProject.app/Contents/MacOS/GanttProject", str(tmp_path / "my stream" / "a-latest.gan")],
        ["/Applications/GanttProject.app/Contents/MacOS/GanttProject"],  # started empty
        ["java", "-classpath", "/opt/ganttproject/lib/ganttproject.jar", "net.Main", str(other)],  # Linux
        ["vim", str(tmp_path / "ganttproject" / "notes.gan")],  # GanttProject only in its file: not GanttProject
    ]
    assert open_files(processes=lambda: commands) == {gan.resolve(), other.resolve()}


def test_open_files_of_this_machine_are_read_without_errors() -> None:
    assert isinstance(open_files(), set)  # psutil on the real processes: those of other users are skipped
