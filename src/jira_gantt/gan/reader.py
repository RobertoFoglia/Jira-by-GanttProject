"""Reading an existing `.gan`, including one changed by hand in GanttProject.

Tasks are linked to Jira issues only through the "Jira ID" column (also under its older names): the task name and
everything else can change. The tree is kept as it is, so a new version can be derived from it without losing anything
the user did in GanttProject (manual tasks, notes, colors, resources, views, baselines).
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from lxml import etree

from jira_gantt.gan import columns, notes


@dataclass
class GanTask:
    id: int
    element: etree._Element
    parent: GanTask | None
    children: list[GanTask] = field(default_factory=list)

    @property
    def name(self) -> str:
        return self.element.get("name", "")

    @property
    def start(self) -> date:
        return date.fromisoformat(self.element.get("start", "1970-01-01"))

    @property
    def duration(self) -> int:
        return int(self.element.get("duration", "0"))

    @property
    def complete(self) -> int:
        return int(float(self.element.get("complete", "0")))

    @property
    def color(self) -> str:
        return self.element.get("color", "")

    @property
    def is_summary(self) -> bool:
        return bool(self.children)

    @property
    def note(self) -> notes.Note:
        return notes.parse(self.element.findtext("notes"))

    def walk(self) -> list[GanTask]:
        result = [self]
        for child in self.children:
            result.extend(child.walk())
        return result


@dataclass
class GanFile:
    tree: etree._ElementTree
    column_ids: dict[str, str]  # canonical column name → tpcN, older names resolved
    roots: list[GanTask]

    @property
    def project(self) -> etree._Element:
        return self.tree.getroot()

    def tasks(self) -> list[GanTask]:
        return [task for root in self.roots for task in root.walk()]

    def by_id(self) -> dict[int, GanTask]:
        return {task.id: task for task in self.tasks()}

    def value(self, task: GanTask, column: str) -> str:
        column_id = self.column_ids.get(column)
        if column_id is None:
            return ""
        for prop in task.element.findall("customproperty"):
            if prop.get("taskproperty-id") == column_id:
                return prop.get("value", "")
        return ""

    def key_of(self, task: GanTask) -> str:
        return self.value(task, columns.KEY)

    def by_key(self) -> dict[str, GanTask]:
        return {key: task for task in self.tasks() if (key := self.key_of(task))}

    def parent_keys(self) -> dict[str, str | None]:
        """For every task linked to Jira, the nearest ancestor linked to Jira (None at the top or under groups)."""
        found: dict[str, str | None] = {}

        def visit(task: GanTask, above: str | None) -> None:
            key = self.key_of(task)
            if key:
                found[key] = above
            for child in task.children:
                visit(child, key or above)

        for root in self.roots:
            visit(root, None)
        return found

    def next_id(self) -> int:
        """Never an id used before: baselines keep the ids of deleted tasks, a new task must not inherit them."""
        used = [task.id for task in self.tasks()]
        used += [int(t.get("id", "0")) for t in self.project.iterfind("previous/previous-tasks/previous-task")]
        return max(used, default=-1) + 1

    def baselines(self) -> list[str]:
        return [b.get("name", "") for b in self.project.findall("previous/previous-tasks")]

    def baseline(self, name: str) -> dict[int, tuple[date, int]]:
        for b in self.project.findall("previous/previous-tasks"):
            if b.get("name") == name:
                return {
                    int(t.get("id", "0")): (
                        date.fromisoformat(t.get("start", "1970-01-01")),
                        int(t.get("duration", "0")),
                    )
                    for t in b.findall("previous-task")
                }
        return {}

    def copy(self) -> GanFile:
        return parse_tree(copy.deepcopy(self.tree))


def read_gan(path: Path) -> GanFile:
    parser = etree.XMLParser(strip_cdata=False, remove_blank_text=True)
    return parse_tree(etree.parse(str(path), parser))


def parse_tree(tree: etree._ElementTree) -> GanFile:
    root = tree.getroot()
    tasks_element = root.find("tasks")
    if tasks_element is None:
        raise ValueError("not a GanttProject file: <tasks> is missing")
    return GanFile(tree, _column_ids(tasks_element), [_task(e, None) for e in tasks_element.findall("task")])


def _task(element: etree._Element, parent: GanTask | None) -> GanTask:
    task = GanTask(int(element.get("id", "0")), element, parent)
    task.children = [_task(child, task) for child in element.findall("task")]
    return task


def _column_ids(tasks_element: etree._Element) -> dict[str, str]:
    by_name = {
        p.get("name", ""): p.get("id", "")
        for p in tasks_element.findall("taskproperties/taskproperty")
        if p.get("type") == "custom"
    }
    found: dict[str, str] = {}
    for name, _ in columns.JIRA_COLUMNS:
        for candidate in (name, *columns.OLD_NAMES.get(name, ())):
            if candidate in by_name:
                found[name] = by_name[candidate]
                break
    return found
