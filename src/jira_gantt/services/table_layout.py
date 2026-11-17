"""The task table of the latest version, saved from the viewer: order, widths and visible columns.

It is the same change GanttProject makes when it saves: only the `<field>`s of `<view id="gantt-chart">`; tasks,
dates, allocations, baselines and everything else stay as they are, so the next pull finds no planning changes. Only
the latest version is written (older versions are history), and only if the file has not changed since the page
read it: a save made in GanttProject meanwhile is never overwritten.
"""

from collections.abc import Callable
from dataclasses import dataclass

from lxml import etree

from jira_gantt.gan import GanValidationError, validate
from jira_gantt.gan.builder import set_view_columns
from jira_gantt.gan.reader import GanFile, read_gan
from jira_gantt.services.streams import StreamError
from jira_gantt.services.targets import Target
from jira_gantt.services.view import revision


class StaleFileError(StreamError):
    """The file changed after the page read it."""


@dataclass(frozen=True)
class SavedLayout:
    file: str
    revision: str


def save_columns(target: Target, loaded_revision: str, layout: list[tuple[str, int]]) -> SavedLayout:
    """Writes the visible columns `(id, width)`, in order, into the task table of the target's `.gan`."""

    def change(gan: GanFile) -> None:
        try:
            set_view_columns(gan.project, layout)
        except ValueError as exc:
            raise StreamError(f"invalid column layout: {exc}") from exc

    return write_latest(target, loaded_revision, change)


def write_latest(target: Target, loaded_revision: str, change: Callable[[GanFile], None]) -> SavedLayout:
    """Applies a change of the viewer to the latest version: only if the file did not change since the page read it,
    validated with the XSD and written atomically."""
    if not target.editable:
        raise StreamError("an older version: older versions are never changed")
    if revision(target) != loaded_revision:
        raise StaleFileError("the file changed since the page read it (saved in GanttProject?): reload the page")
    resolved = target.path.resolve(strict=True)
    gan = read_gan(resolved)
    change(gan)
    errors = validate(gan.tree)
    if errors:
        raise GanValidationError(errors)
    content = etree.tostring(gan.tree, xml_declaration=True, encoding="UTF-8", pretty_print=True)
    temporary = resolved.with_name(f".{resolved.name}.tmp")
    temporary.write_bytes(content)
    temporary.replace(resolved)  # atomic: GanttProject or the watcher never see half a file
    return SavedLayout(str(target.path), revision(target))
