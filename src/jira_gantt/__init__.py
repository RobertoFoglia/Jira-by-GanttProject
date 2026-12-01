"""jira-by-ganttproject: follows project streams between Jira and GanttProject."""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("jira-by-ganttproject")
except PackageNotFoundError:  # pragma: no cover - only when the package is not installed
    __version__ = "0.0.0"
