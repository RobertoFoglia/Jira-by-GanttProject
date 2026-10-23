"""Le colonne personalizzate che legano un task del `.gan` alla sua issue Jira.

Si riconoscono per **nome**, non per id: l'«ID Jira» (la chiave della issue, es. PROJ-123) è il
legame fra task e issue.
"""

from typing import Final

KEY: Final = "ID Jira"
KEY_OLD_NAMES: Final = ("Chiave Jira",)  # nome usato nei .gan generati fino al 2026-10-23: va riconosciuto in lettura
TYPE: Final = "Tipo"
STATUS: Final = "Stato"
ASSIGNEE: Final = "Assegnatario"
STORY_POINTS: Final = "Story point"
JIRA_DUE_DATE: Final = "Scadenza Jira"
ESTIMATE_SOURCE: Final = "Fonte stima"
JIRA_ESTIMATE_DAYS: Final = "Stima Jira (gg)"
STARTED_AT: Final = "In corso dal"

# (nome, valuetype del .gan), nell'ordine in cui compaiono nel file
JIRA_COLUMNS: Final = (
    (KEY, "text"),
    (TYPE, "text"),
    (STATUS, "text"),
    (ASSIGNEE, "text"),
    (STORY_POINTS, "double"),
    (JIRA_DUE_DATE, "date"),
    (ESTIMATE_SOURCE, "text"),
    (JIRA_ESTIMATE_DAYS, "int"),
    (STARTED_AT, "date"),  # in fondo: le colonne nuove si aggiungono sempre dopo, gli id esistenti non cambiano
)
