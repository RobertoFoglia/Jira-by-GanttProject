import subprocess
from pathlib import Path

import pytest

from jira_gantt.services.launch import open_files, open_in_ganttproject
from jira_gantt.services.streams import StreamError
from jira_gantt.services.targets import Target


@pytest.fixture
def app(tmp_path: Path) -> Path:
    path = tmp_path / "GanttProject.app"
    path.mkdir()
    return path


def test_one_instance_per_file(app: Path) -> None:
    commands: list[list[str]] = []
    pauses: list[float] = []
    targets = [Target(Path("/s/a/a-latest.gan"), "v002", "a"), Target(Path("/s/b/b-latest.gan"), "v001", "b")]
    launched = open_in_ganttproject(
        targets, app, run=lambda command, **_: commands.append(command), pause=pauses.append, platform="darwin"
    )
    assert commands == [
        ["open", "-n", "-a", str(app), "--args", "/s/a/a-latest.gan"],
        ["open", "-n", "-a", str(app), "--args", "/s/b/b-latest.gan"],
    ]
    assert len(pauses) == 1  # between the two instances only
    assert [item.target.slug for item in launched] == ["a", "b"]


def test_macos_only(app: Path) -> None:
    with pytest.raises(StreamError, match="macOS"):
        open_in_ganttproject([], app, platform="linux")


def test_missing_app(tmp_path: Path) -> None:
    with pytest.raises(StreamError, match="JIRA_GANTT_GANTTPROJECT_APP"):
        open_in_ganttproject([], tmp_path / "missing.app", platform="darwin")


def test_open_files_come_from_the_running_instances(tmp_path: Path) -> None:
    app = Path("/Applications/GanttProject.app")
    gan = tmp_path / "my stream" / "a-v002.gan"
    gan.parent.mkdir()
    gan.write_text("<project/>")
    (tmp_path / "my stream" / "a-latest.gan").symlink_to("a-v002.gan")
    listed = "\n".join(
        [
            f"  {app}/Contents/MacOS/GanttProject {tmp_path}/my stream/a-latest.gan",  # spaces in the path
            f"{app}/Contents/MacOS/GanttProject",  # started empty
            "/usr/bin/vim notes.gan",  # not GanttProject
        ]
    )

    def run(command: list[str], **_: object) -> subprocess.CompletedProcess[str]:
        assert command[0] == "ps"
        return subprocess.CompletedProcess(command, 0, stdout=listed)

    assert open_files(app, run=run, platform="darwin") == {gan.resolve()}
    assert open_files(app, run=run, platform="linux") == set()
