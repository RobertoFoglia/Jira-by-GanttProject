"""Several Gantts at the same time in GanttProject: one independent instance per file (macOS, `open -n`).

A GanttProject instance holds one project; `open -n -a GanttProject` starts a new one each time. The instances are
started a little apart, so they do not race on the shared preferences at start-up.
"""

import subprocess
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from jira_gantt.services.streams import StreamError
from jira_gantt.services.targets import Target

FILE_AT_START_UP = True  # the file is passed to the instance; False: empty instances, opened with Project → Open
PAUSE_S = 2.0


@dataclass(frozen=True)
class Launched:
    target: Target
    command: list[str]
    opened: bool  # False: the instance starts empty, the file is to be opened by hand


def open_in_ganttproject(
    targets: list[Target],
    app: Path,
    *,
    run: Callable[..., object] = subprocess.run,
    pause: Callable[[float], None] = time.sleep,
    platform: str = sys.platform,
) -> list[Launched]:
    if platform != "darwin":
        raise StreamError("opening GanttProject instances is supported on macOS only")
    if not app.exists():
        raise StreamError(f"GanttProject not found in {app}: set JIRA_GANTT_GANTTPROJECT_APP in .env")
    launched = []
    for n, target in enumerate(targets):
        if n:
            pause(PAUSE_S)
        command = ["open", "-n", "-a", str(app)]
        if FILE_AT_START_UP:
            command += ["--args", str(target.path)]
        try:
            run(command, check=True, capture_output=True)
        except (OSError, subprocess.CalledProcessError) as exc:
            raise StreamError(f"GanttProject could not be started for {target.label}: {exc}") from exc
        launched.append(Launched(target, command, FILE_AT_START_UP))
    return launched
