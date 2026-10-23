"""jira-gantt: segue gli stream di progetto tra Jira e GanttProject."""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("jira-gantt")
except PackageNotFoundError:  # pragma: no cover - solo se il pacchetto non è installato
    __version__ = "0.0.0"
