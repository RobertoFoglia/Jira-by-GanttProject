"""A baseline deleted from the viewer (the × on its name): removed from the latest version of the stream.

Only the latest version is changed, as for the task table (`services/table_layout.py`): the older versions keep the
baseline. "Stream created" is the starting reference of the stream (and the last fallback of the planning Jira
knows), so it is never deleted. Tasks, dates and the other baselines stay as they are.
"""

from jira_gantt.gan.builder import CREATION_BASELINE, remove_baseline
from jira_gantt.gan.reader import GanFile
from jira_gantt.services.streams import StreamError
from jira_gantt.services.table_layout import SavedLayout, write_latest
from jira_gantt.services.targets import Target


def delete_baseline(target: Target, loaded_revision: str, name: str) -> SavedLayout:
    if name == CREATION_BASELINE:
        raise StreamError(f'"{CREATION_BASELINE}" is the starting reference of the stream: it is never deleted')

    def change(gan: GanFile) -> None:
        if not remove_baseline(gan.project, name):
            raise StreamError(f'no baseline "{name}" in the file')

    return write_latest(target, loaded_revision, change)
