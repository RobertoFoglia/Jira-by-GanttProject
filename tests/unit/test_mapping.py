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


def test_history_dates_follow_the_workflow_not_the_category() -> None:
    from jira_gantt.jira.mapping import apply_history, status_categories, status_transitions
    from jira_gantt.models.jira import Phase
    from jira_gantt.models.workflow import Workflow
    from tests.conftest import STATUSES

    # like a real issue: In Progress, Under Review, Approved, then Released six days later (Jira rewrites the
    # resolution date on release)
    raw = raw_issue(
        "PROJ-2789",
        "Story",
        status="Released",
        resolved="2026-10-13",
        history=[
            ("2026-09-10", "In Progress"),
            ("2026-10-07", "Under Review"),
            ("2026-10-07", "Approved"),
            ("2026-10-13", "Released"),
        ],
    )
    workflow = Workflow()
    issue = to_issue(raw, IDS, workflow)
    apply_history(issue, status_transitions(raw), workflow, status_categories(STATUSES))
    assert issue.phase is Phase.RELEASED
    assert (issue.started_at, issue.ready_at, issue.released_at) == (
        date(2026, 9, 10),
        date(2026, 10, 7),
        date(2026, 10, 13),
    )
    assert issue.resolution_date == date(2026, 10, 13)


def test_review_since_is_the_start_of_the_current_review() -> None:
    from jira_gantt.jira.mapping import apply_history, status_categories, status_transitions
    from jira_gantt.models.workflow import Workflow
    from tests.conftest import STATUSES

    raw = raw_issue(
        "PROJ-2762",
        "Story",
        status="Under Review",
        history=[
            ("2026-08-03", "In Progress"),
            ("2026-09-14", "Under Review"),
            ("2026-09-18", "In Progress"),
            ("2026-10-01", "Under Review"),
        ],
    )
    workflow = Workflow()
    issue = to_issue(raw, IDS, workflow)
    apply_history(issue, status_transitions(raw), workflow, status_categories(STATUSES))
    assert (issue.started_at, issue.review_since) == (date(2026, 8, 3), date(2026, 10, 1))


def test_flag_value_date_and_only_the_flag_comment() -> None:
    from jira_gantt.jira.mapping import flag_comment, last_flag_added
    from tests.conftest import FLAGGED

    raw = raw_issue("FD-7", "Story", flag="Impedimento", flag_at="2026-08-03", flag_comment="Waiting for the VPN")
    issue = to_issue(raw, FieldIds(story_points=None, epic_link=None, flagged=FLAGGED))
    assert issue.flag == "Impedimento"
    change = last_flag_added(raw)
    assert change is not None
    assert (change.at.date(), change.author) == (date(2026, 8, 3), "lbianchi")
    comments = raw["fields"]["comment"]["comments"]
    assert flag_comment(comments, change) == "Waiting for the VPN"  # "(flag)" line removed, other comments ignored
    assert flag_comment([c for c in comments if c["author"]["name"] != "lbianchi"], change) is None


def test_flagged_field_is_found_in_any_language() -> None:
    ids = resolve_field_ids([{"id": "customfield_9", "name": "Contrassegnato", "schema": {}}])
    assert ids.flagged == "customfield_9"
