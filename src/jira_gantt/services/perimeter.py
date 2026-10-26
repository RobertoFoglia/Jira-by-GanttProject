"""Changing the perimeter of an existing stream: tickets, JQL queries and exclusions in `stream.toml`.

`stream.toml` is the only file in `streams/` that changes: it is the definition of the stream, not its history. Every
change is recorded in its `perimeter_history`; each version also keeps the perimeter it used in its `.export.json`.
The issues added or removed enter or leave the Gantt at the next pull.
"""

from dataclasses import dataclass, field
from datetime import datetime

from jira_gantt.models.stream import Perimeter, PerimeterChange, StreamDefinition, normalize_keys
from jira_gantt.services.streams import StreamError, StreamStore


@dataclass(frozen=True)
class PerimeterEdit:
    add_tickets: list[str] = field(default_factory=list)
    add_jqls: list[str] = field(default_factory=list)
    remove_tickets: list[str] = field(default_factory=list)
    remove_jqls: list[str] = field(default_factory=list)
    exclude: list[str] = field(default_factory=list)
    include: list[str] = field(default_factory=list)


def edit_perimeter(store: StreamStore, slug: str, edit: PerimeterEdit, now: datetime) -> StreamDefinition:
    definition = store.load(slug)
    perimeter = definition.perimeter
    tickets, jqls, exclude = list(perimeter.tickets), list(perimeter.jqls), list(perimeter.exclude)
    changes: list[str] = []

    for key in normalize_keys(edit.add_tickets):
        if key not in tickets:
            tickets.append(key)
            changes.append(f"added ticket {key}")
    for jql in _clean(edit.add_jqls):
        if jql not in jqls:
            jqls.append(jql)
            changes.append(f"added JQL {jql}")
    for key in normalize_keys(edit.remove_tickets):
        if key not in tickets:
            raise StreamError(f"ticket {key} is not in the perimeter of '{slug}'")
        tickets.remove(key)
        changes.append(f"removed ticket {key}")
    for jql in _clean(edit.remove_jqls):
        if jql not in jqls:
            raise StreamError(f"JQL not in the perimeter of '{slug}': {jql}")
        jqls.remove(jql)
        changes.append(f"removed JQL {jql}")
    for key in normalize_keys(edit.exclude):
        if key not in exclude:
            exclude.append(key)
            changes.append(f"excluded {key}")
    for key in normalize_keys(edit.include):
        if key not in exclude:
            raise StreamError(f"{key} is not excluded in '{slug}'")
        exclude.remove(key)
        changes.append(f"included again {key}")

    if not changes:
        raise StreamError("nothing to change in the perimeter")
    updated = definition.model_copy(
        update={
            "perimeter": Perimeter(tickets=tickets, jqls=jqls, exclude=exclude),
            "perimeter_history": [
                *definition.perimeter_history,
                *(PerimeterChange(at=now, change=change) for change in changes),
            ],
        }
    )
    store.save_definition(updated)
    return updated


def _clean(jqls: list[str]) -> list[str]:
    return [jql.strip() for jql in jqls if jql.strip()]
