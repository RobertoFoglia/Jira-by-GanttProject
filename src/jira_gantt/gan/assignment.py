"""Who works on a task in the `.gan`: the resources allocated to it, as assigned in GanttProject.

The assignee of an issue is the resource allocated to its work: the task itself, or its segments when the issue is
split by suspensions (the responsible resource first). Tasks with child issues have no assignee of their own.
Resources are named with the Jira display name.
"""

from lxml import etree

from jira_gantt.gan import columns
from jira_gantt.gan.reader import GanFile, GanTask

DEFAULT_ROLE = "Default:1"


def work_tasks(gan: GanFile, task: GanTask) -> list[GanTask]:
    """The tasks carrying the work of an issue: itself, or its segments; none if it has child issues."""
    segments = [child for child in task.children if gan.value(child, columns.SEGMENT_OF)]
    if len(segments) < len(task.children):
        return []
    return segments or [task]


def assignee_of(gan: GanFile, task: GanTask) -> str | None:
    ids = {str(t.id) for t in work_tasks(gan, task)}
    if not ids:
        return None
    resources = _resources(gan)
    allocated = [a for a in gan.project.iter("allocation") if a.get("task-id") in ids]
    allocated.sort(key=lambda a: a.get("responsible") != "true")
    for allocation in allocated:
        if (name := resources.get(allocation.get("resource-id", ""))) is not None:
            return name
    return None


def set_assignee(gan: GanFile, task: GanTask, name: str | None) -> None:
    """Allocates the work of an issue to one resource (added if missing); None removes the allocations."""
    ids = [str(t.id) for t in work_tasks(gan, task)]
    allocations = gan.project.find("allocations")
    if not ids or allocations is None:
        return
    for allocation in list(allocations):
        if allocation.get("task-id") in ids:
            allocations.remove(allocation)
    if name is None:
        return
    resource_id = ensure_resource(gan, name)
    for task_id in ids:
        etree.SubElement(
            allocations,
            "allocation",
            attrib={
                "task-id": task_id,
                "resource-id": resource_id,
                "function": DEFAULT_ROLE,
                "responsible": "true",
                "load": "100.0",
            },
        )


def _resources(gan: GanFile) -> dict[str, str]:
    return {r.get("id", ""): r.get("name", "") for r in gan.project.iter("resource")}


def ensure_resource(gan: GanFile, name: str) -> str:
    """The id of the resource with this name, added if missing."""
    for resource_id, resource_name in _resources(gan).items():
        if resource_name == name:
            return resource_id
    resources = gan.project.find("resources")
    if resources is None:
        resources = etree.Element("resources")
        allocations = gan.project.find("allocations")
        if allocations is not None:
            allocations.addprevious(resources)
        else:
            gan.project.append(resources)
    new_id = str(max((int(i) for i in _resources(gan) if i.isdigit()), default=-1) + 1)
    etree.SubElement(resources, "resource", id=new_id, name=name, function=DEFAULT_ROLE, contacts="", phone="")
    return new_id
