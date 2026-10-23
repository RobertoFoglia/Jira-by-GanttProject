from datetime import date

from jira_gantt.jira.mapping import FieldIds, resolve_field_ids, to_issue
from jira_gantt.models.jira import IssueKind, StatusCategory
from tests.conftest import EPIC_LINK, STORY_POINTS, raw_issue

IDS = FieldIds(story_points=STORY_POINTS, epic_link=EPIC_LINK)


def test_resolve_field_ids_by_schema_and_name() -> None:
    ids = resolve_field_ids(
        [
            {
                "id": "customfield_1",
                "name": "Collegamento epica",  # field names depend on the Jira language: the schema decides
                "schema": {"custom": "com.pyxis.greenhopper.jira:gh-epic-link"},
            },
            {"id": "customfield_2", "name": "Story Points"},
        ]
    )
    assert ids == FieldIds(story_points="customfield_2", epic_link="customfield_1")
    assert ids.requested()[-2:] == ["customfield_2", "customfield_1"]


def test_story_with_epic_link_estimates_and_links() -> None:
    raw = raw_issue(
        "FD-2", "Story", epic="FD-1", remaining_h=16, original_h=24, blocks=["FD-3"], assignee="Laura", story_points=5
    )
    issue = to_issue(raw, IDS)
    assert issue.kind is IssueKind.STORY
    assert issue.epic_key == "FD-1"
    assert issue.parent_key is None
    assert issue.remaining_estimate_s == 16 * 3600
    assert issue.original_estimate_s == 24 * 3600
    assert issue.blocks == ["FD-3"]
    assert issue.assignee == "Laura"
    assert issue.story_points == 5


def test_subtask_parent_and_done_resolution() -> None:
    issue = to_issue(raw_issue("FD-21", "Sub-task", parent="FD-2", category="done", resolved="2026-10-20"), IDS)
    assert issue.kind is IssueKind.SUBTASK
    assert issue.parent_key == "FD-2"
    assert issue.is_done
    assert issue.resolution_date == date(2026, 10, 20)


def test_italian_type_names_and_unknown_category() -> None:  # Jira data can be in any language
    epic = to_issue(raw_issue("FD-1", "Epica"), IDS)
    story = to_issue(raw_issue("FD-2", "Storia"), IDS)
    task = to_issue(raw_issue("FD-3", "Attività", category="weird"), IDS)
    assert (epic.kind, story.kind, task.kind) == (IssueKind.EPIC, IssueKind.STORY, IssueKind.TASK)
    assert task.status_category is StatusCategory.NEW


def test_inward_blocks_link_and_cloud_parent_epic() -> None:
    raw = raw_issue("FD-5", "Task")
    raw["fields"]["issuelinks"] = [{"type": {"name": "Blocks"}, "inwardIssue": {"key": "FD-9"}}]
    raw["fields"]["parent"] = {"key": "FD-1", "fields": {"issuetype": {"name": "Epic"}}}
    issue = to_issue(raw, FieldIds(story_points=None, epic_link=None))
    assert issue.blocked_by == ["FD-9"]
    assert issue.epic_key == "FD-1"
    assert issue.parent_key is None


def test_first_start_date_uses_status_category_and_first_transition() -> None:
    from jira_gantt.jira.mapping import first_start_date, in_progress_status_ids
    from tests.conftest import STATUSES

    in_progress = in_progress_status_ids(STATUSES)
    assert in_progress == frozenset({"3", "10001"})  # "In Review" too: the category counts
    raw = {
        "key": "FD-9",
        "changelog": {
            "histories": [
                {"created": "2026-10-12T09:00:00.000+0200", "items": [{"field": "status", "to": "10001"}]},
                {"created": "2026-10-05T09:00:00.000+0200", "items": [{"field": "summary", "to": "x"}]},
                {"created": "2026-10-08T09:00:00.000+0200", "items": [{"field": "status", "to": "3"}]},
                {"created": "2026-10-20T09:00:00.000+0200", "items": [{"field": "status", "to": "6"}]},
            ]
        },
    }
    assert first_start_date(raw, in_progress) == date(2026, 10, 8)
    assert first_start_date({"key": "FD-10"}, in_progress) is None
