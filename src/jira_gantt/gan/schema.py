"""Validation of a `.gan` against the schema derived from the GanttProject 3.4 source code."""

from collections.abc import Iterable
from functools import cache
from importlib.resources import files
from typing import Any, cast

from lxml import etree

XSD_NAME = "ganttproject-3.4.xsd"


class GanValidationError(Exception):
    def __init__(self, errors: list[str]) -> None:
        self.errors = errors
        super().__init__("the .gan does not match the 3.4 schema:\n" + "\n".join(errors))


@cache
def _schema() -> etree.XMLSchema:
    source = files("jira_gantt.resources").joinpath(XSD_NAME).read_bytes()
    return etree.XMLSchema(etree.fromstring(source))


def validate(document: etree._ElementTree) -> list[str]:
    """Validation errors with line and message; an empty list if the document is valid."""
    schema = _schema()
    if schema.validate(document):
        return []
    log = cast(Iterable[Any], schema.error_log)  # the lxml stubs do not declare iteration
    return [f"line {error.line}: {error.message}" for error in log]
