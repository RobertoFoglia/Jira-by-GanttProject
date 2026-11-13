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
TEST_PLANNED_ON: Final = "Test planned on"  # set by hand: when the test of an issue in review starts
TEST_DAYS: Final = "Test days"  # set by hand: how long the test lasts (empty: 1 day)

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
    (SEGMENT_OF, "text"),
    (TEST_PLANNED_ON, "date"),
    (TEST_DAYS, "int"),  # new columns are always appended at the end, so existing ids never change
)

# columns the user fills in GanttProject: the application never writes them
USER_COLUMNS: Final = frozenset({TEST_PLANNED_ON, TEST_DAYS})

# TaskDefaultColumn of GanttProject (verified in 3.3): id → (name shown, width). They need no taskproperty.
DEFAULT_COLUMNS: Final = {
    "tpd0": ("Type", 40),
    "tpd1": ("Priority", 70),
    "tpd2": ("Info", 40),
    "tpd3": ("Name", 320),
    "tpd4": ("Begin date", 100),
    "tpd5": ("End date", 100),
    "tpd6": ("Duration", 70),
    "tpd7": ("Completion", 80),
    "tpd8": ("Coordinator", 140),
    "tpd9": ("Predecessors", 110),
    "tpd10": ("ID", 50),
    "tpd11": ("Outline number", 90),
    "tpd13": ("Resources", 160),
    "tpd14": ("Color", 80),
    "tpd15": ("Notes", 200),
}
