"""jira-gantt: follows project streams between Jira and GanttProject."""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("jira-gantt")
except PackageNotFoundError:  # pragma: no cover - only when the package is not installed
    __version__ = "0.0.0"
