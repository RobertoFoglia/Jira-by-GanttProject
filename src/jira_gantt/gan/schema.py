"""Convalida di un `.gan` con lo schema ricavato dal sorgente di GanttProject 3.4."""

from collections.abc import Iterable
from functools import cache
from importlib.resources import files
from typing import Any, cast

from lxml import etree

XSD_NAME = "ganttproject-3.4.xsd"


class GanValidationError(Exception):
    def __init__(self, errors: list[str]) -> None:
        self.errors = errors
        super().__init__("il .gan non rispetta lo schema 3.4:\n" + "\n".join(errors))


@cache
def _schema() -> etree.XMLSchema:
    source = files("jira_gantt.resources").joinpath(XSD_NAME).read_bytes()
    return etree.XMLSchema(etree.fromstring(source))


def validate(document: etree._ElementTree) -> list[str]:
    """Gli errori di convalida, con riga e messaggio; lista vuota se il documento è valido."""
    schema = _schema()
    if schema.validate(document):
        return []
    log = cast(Iterable[Any], schema.error_log)  # gli stub di lxml non dichiarano l'iterazione
    return [f"riga {error.line}: {error.message}" for error in log]
