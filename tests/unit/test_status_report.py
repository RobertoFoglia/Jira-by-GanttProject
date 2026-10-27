from pathlib import Path

import pytest

from jira_gantt.config import Settings
from jira_gantt.jira.client import JiraClient
from jira_gantt.services.pull import pull_stream
from jira_gantt.services.status_report import status_report
from jira_gantt.services.streams import StreamError, StreamStore
from tests.conftest import FakeJira, raw_issue
from tests.unit.test_pull import LATER, week_of_work


def test_status_compares_with_the_last_weekly_baseline(
    store: StreamStore, stream_example: FakeJira, client: JiraClient, settings: Settings
) -> None:
    week_of_work(stream_example)
    stream_example.issues.remove(stream_example.by_key()["FD-21"])
    stream_example.add(
        raw_issue(
            "FD-21",
            "Sub-task",
            "Signing service",
            parent="FD-2",
            status="Approved",
            spent_h=40,
            history=[("2026-10-15", "In Progress"), ("2026-10-27", "Approved")],
        )
    )
    pull_stream("digital-signature", client=client, settings=settings, now=LATER)

    result = status_report("digital-signature", settings=settings, now=LATER)

    s = result.summary
    assert (s.baseline, s.week) == ("Week 2026-W43", "2026-W44")
    assert [row[0] for row in s.ready_this_week] == ["FD-21"]
    slipped = {row[0]: row for row in s.slipped}
    assert slipped["FD-3"][2:] == ("2026-10-28", "2026-10-30", 2)  # started late: ends two working days later
    report = Path(result.path).read_text(encoding="utf-8")
    assert '## Slipped since "Week 2026-W43"' in report
    assert s.snapshot_at == f"{LATER:%Y-%m-%d %H:%M}"  # the Jira read of the latest version (the pull)
    assert f"(Jira data read on {s.snapshot_at})" in report
    assert Path(result.path).name == "status-2026-10-29.md"
    assert Path(result.path).parent.name == "history"
    assert Path(result.latest).name == "digital-signature-latest.status.md"
    again = status_report("digital-signature", settings=settings, now=LATER)
    assert Path(again.path).name == "status-2026-10-29-2.md"  # never overwritten


def test_unknown_baseline_is_an_error(store: StreamStore, settings: Settings) -> None:
    with pytest.raises(StreamError, match="baseline 'Nope' not found"):
        status_report("digital-signature", settings=settings, now=LATER, baseline="Nope")
