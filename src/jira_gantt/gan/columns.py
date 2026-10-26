"""The custom columns linking a `.gan` task to its Jira issue.

Columns are recognised by **name**, not by id: "Jira ID" (the issue key, e.g. PROJ-123) is the link between task and
issue. Files generated before the English translation use the Italian names in `OLD_NAMES`: they must still be
recognised when reading.
"""

from typing import Final

KEY: Final = "Jira ID"
TYPE: Final = "Type"
STATUS: Final = "Status"
ASSIGNEE: Final = "Assignee"
STORY_POINTS: Final = "Story points"
JIRA_DUE_DATE: Final = "Jira due date"
ESTIMATE_SOURCE: Final = "Estimate source"
JIRA_ESTIMATE_DAYS: Final = "Jira estimate (days)"
STARTED_AT: Final = "In progress since"
UNDER_REVIEW_SINCE: Final = "Under review since"
RELEASED_ON: Final = "Released on"
SEGMENT_OF: Final = "Segment of"  # on the parts of an issue split by suspensions: the Jira ID of the issue

# Earlier names of each column, for reading older .gan files
OLD_NAMES: Final = {
    KEY: ("ID Jira", "Chiave Jira"),
    TYPE: ("Tipo",),
    STATUS: ("Stato",),
    ASSIGNEE: ("Assegnatario",),
    STORY_POINTS: ("Story point",),
    JIRA_DUE_DATE: ("Scadenza Jira",),
    ESTIMATE_SOURCE: ("Fonte stima",),
    JIRA_ESTIMATE_DAYS: ("Stima Jira (gg)",),
    STARTED_AT: ("In corso dal",),
}

# (name, .gan valuetype), in the order they appear in the file
JIRA_COLUMNS: Final = (
    (KEY, "text"),
    (TYPE, "text"),
    (STATUS, "text"),
    (ASSIGNEE, "text"),
    (STORY_POINTS, "double"),
    (JIRA_DUE_DATE, "date"),
    (ESTIMATE_SOURCE, "text"),
    (JIRA_ESTIMATE_DAYS, "int"),
    (STARTED_AT, "date"),
    (UNDER_REVIEW_SINCE, "date"),
    (RELEASED_ON, "date"),
    (SEGMENT_OF, "text"),  # new columns are always appended at the end, so existing ids never change
)
