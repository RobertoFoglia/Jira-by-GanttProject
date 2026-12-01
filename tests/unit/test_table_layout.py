from pathlib import Path

import pytest
from lxml import etree

from jira_gantt.config import Settings
from jira_gantt.gan.reader import read_gan
from jira_gantt.jira.client import JiraClient
from jira_gantt.services.pull import pull_stream
from jira_gantt.services.streams import StreamError, StreamStore
from jira_gantt.services.table_layout import StaleFileError, save_columns
from jira_gantt.services.targets import resolve_targets
from jira_gantt.services.versions import planning_state
from jira_gantt.services.view import revision
from tests.conftest import requires_symlinks
from tests.unit.test_pull import LATER, edit_by_hand

LAYOUT = [("tpc2", 120), ("tpd3", 300), ("tpc0", 90), ("tpd4", 100)]


def view_fields(path: Path) -> list[tuple[str, str]]:
    root = etree.parse(str(path)).getroot()
    return [(f.get("id", ""), f.get("width", "")) for f in root.findall("view[@id='gantt-chart']/field")]


def without_view(path: Path) -> bytes:
    root = etree.parse(str(path), etree.XMLParser(remove_blank_text=True)).getroot()
    for view in root.findall("view[@id='gantt-chart']"):
        root.remove(view)
    return etree.tostring(root)


@requires_symlinks
def test_the_latest_version_gets_the_table_and_nothing_else(store: StreamStore) -> None:
    [target] = resolve_targets(store, ["digital-signature"])
    file = store.latest("digital-signature").gan
    before, planning = without_view(file), planning_state(read_gan(file))
    saved = save_columns(target, revision(target), LAYOUT)
    assert view_fields(file) == [(i, str(w)) for i, w in LAYOUT]
    assert without_view(file) == before  # tasks, dates, allocations, baselines: as they were
    assert planning_state(read_gan(file)) == planning
    assert saved.revision == revision(target) and store.latest_link("digital-signature").is_symlink()
    assert not list(file.parent.glob(".*.tmp"))


def test_older_versions_and_stale_pages_are_refused(store: StreamStore, client: JiraClient, settings: Settings) -> None:
    first = store.latest("digital-signature").gan
    pull_stream("digital-signature", client=client, settings=settings, now=LATER)
    [older] = resolve_targets(store, [str(first)])
    with pytest.raises(StreamError, match="never changed"):
        save_columns(older, revision(older), LAYOUT)
    [latest] = resolve_targets(store, ["digital-signature"])
    loaded = revision(latest)
    edit_by_hand(store.latest("digital-signature").gan, "FD-3", color="#123456")  # saved in GanttProject meanwhile
    with pytest.raises(StaleFileError, match="reload"):
        save_columns(latest, loaded, LAYOUT)
    with pytest.raises(StreamError, match="Name column"):
        save_columns(latest, revision(latest), [("tpc0", 90)])


def test_the_next_pull_keeps_the_table_and_finds_no_changes(
    store: StreamStore, client: JiraClient, settings: Settings
) -> None:
    [target] = resolve_targets(store, ["digital-signature"])
    save_columns(target, revision(target), LAYOUT)
    result = pull_stream("digital-signature", client=client, settings=settings, now=LATER)  # stops on unpushed changes
    assert view_fields(result.gan.gan)[: len(LAYOUT)] == [(i, str(w)) for i, w in LAYOUT]
    assert result.summary.kept_changes == []
