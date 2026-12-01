"""Several Gantts at the same time in GanttProject: one independent instance per file, on macOS, Linux and Windows.

A GanttProject instance holds one project. On macOS `open -n -a GanttProject` starts a new one each time; on Linux
(the `ganttproject` launcher) and Windows (`ganttproject.exe`) every start is a new process, so a new instance,
started detached from the terminal. The instances are started a little apart, so they do not race on the shared
preferences at start-up. The file an instance was started with stays in its command line: `open_files` reads it from
the running processes (psutil), so the viewer knows which files are open right now (a file opened later with
Project → Open is not seen).
"""

import os
import shutil
import subprocess
import sys
import time
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path

import psutil

from jira_gantt.services.streams import StreamError
from jira_gantt.services.targets import Target

FILE_AT_START_UP = True  # the file is passed to the instance; False: empty instances, opened with Project → Open
PAUSE_S = 2.0
_MACOS_APP = Path("/Applications/GanttProject.app")
_LINUX_PLACES = (Path("/opt/ganttproject/ganttproject"), Path("/usr/share/ganttproject/ganttproject"))
_WINDOWS_PROGRAMS = ("ProgramFiles", "ProgramFiles(x86)")  # environment variables of the program folders
# Windows process creation flags (`subprocess.DETACHED_PROCESS`, `CREATE_NEW_PROCESS_GROUP`, defined on Windows only)
_DETACHED = 0x00000008 | 0x00000200


@dataclass(frozen=True)
class Launched:
    target: Target
    command: list[str]
    opened: bool  # False: the instance starts empty, the file is to be opened by hand


def default_app(platform: str = sys.platform, environ: Mapping[str, str] = os.environ) -> Path | None:
    """Where GanttProject is installed by default on this system, or None if it is not found."""
    if platform == "darwin":
        return _MACOS_APP
    if platform == "win32":
        for variable in _WINDOWS_PROGRAMS:
            if folder := environ.get(variable):
                found = sorted(Path(folder).glob("GanttProject*/ganttproject.exe")) or sorted(
                    Path(folder).glob("GanttProject*/ganttproject.bat")
                )
                if found:
                    return found[-1]  # the latest version, by folder name
        return None
    if launcher := shutil.which("ganttproject"):
        return Path(launcher)
    return next((place for place in _LINUX_PLACES if place.exists()), None)


def launch_command(app: Path, file: Path | None, platform: str = sys.platform) -> list[str]:
    """The command starting a new GanttProject instance, with the file to open if any."""
    arguments = [str(file)] if file is not None else []
    if platform == "darwin":
        return ["open", "-n", "-a", str(app), *(["--args", *arguments] if arguments else [])]
    return [str(app), *arguments]


def open_in_ganttproject(
    targets: list[Target],
    app: Path | None,
    *,
    run: Callable[..., object] = subprocess.run,
    spawn: Callable[..., object] = subprocess.Popen,
    pause: Callable[[float], None] = time.sleep,
    platform: str = sys.platform,
) -> list[Launched]:
    app = app or default_app(platform)
    if app is None or not app.exists():
        where = f" in {app}" if app else ""
        raise StreamError(f"GanttProject not found{where}: set JIRA_GANTT_GANTTPROJECT_APP in .env")
    launched = []
    for n, target in enumerate(targets):
        if n:
            pause(PAUSE_S)
        command = launch_command(app, target.path if FILE_AT_START_UP else None, platform)
        try:
            if platform == "darwin":
                run(command, check=True, capture_output=True)  # `open` returns at once
            else:
                _start_detached(command, platform, spawn)
        except (OSError, subprocess.CalledProcessError) as exc:
            raise StreamError(f"GanttProject could not be started for {target.label}: {exc}") from exc
        launched.append(Launched(target, command, FILE_AT_START_UP))
    return launched


def _start_detached(command: list[str], platform: str, spawn: Callable[..., object]) -> None:
    """Starts the instance on its own: closing the terminal does not close GanttProject."""
    quiet = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    if platform == "win32":
        spawn(command, creationflags=_DETACHED, **quiet)
    else:
        spawn(command, start_new_session=True, **quiet)


def open_files(*, processes: Callable[[], Iterable[list[str]]] | None = None) -> set[Path]:
    """The files the running GanttProject instances were started with, resolved (a link to the version it points to).

    A GanttProject process mentions GanttProject outside its `.gan` arguments: the macOS launcher, the Linux script,
    the Windows exe, or the Java process they start (its class path)."""
    files = set()
    for command in (processes or _command_lines)():
        others = [argument for argument in command if not argument.endswith(".gan")]
        if any("ganttproject" in argument.lower() for argument in others):
            files |= {Path(argument).resolve() for argument in command if argument.endswith(".gan")}
    return files


def _command_lines() -> Iterable[list[str]]:
    for process in psutil.process_iter(["cmdline"], ad_value=None):  # processes of other users: no access, skipped
        command = process.info.get("cmdline")
        if command:
            yield command
