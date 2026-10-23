"""Colore delle barre in base allo stato della issue (le tre categorie di Jira più il rosso), e motivi di rischio.

Si applica la prima regola vera, in quest'ordine (vedi CLAUDE.md, «Colore delle barre»):
1. verde: issue chiusa (vince sempre);
2. rosso, bloccato: stato «bloccato», oppure issue già in corso con un link «is blocked by» verso una issue dello
   stream non chiusa (per una issue da fare quel link è solo la dipendenza della pianificazione);
3. rosso, in ritardo: l'ultimo giorno del task cade dopo la scadenza Jira, o è già passato;
4. blu: in corso; 5. grigio: da fare.
Task senza issue e issue non più in Jira: grigio chiaro.

Il «a rischio» non ha un colore: i motivi (da stimare, scadenza Jira entro 5 giorni lavorativi) vanno nella nota del
task, accanto al colore dello stato.

«Oggi» è la data della versione, non l'orologio: lo stesso piano dà sempre gli stessi colori.
"""

from datetime import date, timedelta
from enum import StrEnum
from typing import Final

from jira_gantt.models.jira import JiraIssue, StatusCategory
from jira_gantt.services.plan import EstimateSource, PlanTask
from jira_gantt.workdays import WorkCalendar

AT_RISK_WORKDAYS: Final = 5
BLOCKED_STATUS_WORDS: Final = ("blocc", "blocked", "imped")
GONE_FROM_JIRA: Final = "non più in jira"
RISK_NOTE_TITLE: Final = "A rischio"


class BarStatus(StrEnum):
    DONE = "completato"
    BLOCKED = "bloccato"
    LATE = "in ritardo"
    IN_PROGRESS = "in corso"
    TO_DO = "da fare"
    OUTSIDE_JIRA = "fuori Jira"


PALETTE: Final = {
    BarStatus.DONE: "#43A047",
    BarStatus.BLOCKED: "#E53935",
    BarStatus.LATE: "#E53935",
    BarStatus.IN_PROGRESS: "#1E88E5",
    BarStatus.TO_DO: "#9E9E9E",
    BarStatus.OUTSIDE_JIRA: "#CFD8DC",
}

# (colore, nome, significato), per la legenda del report
LEGEND: Final = (
    ("Verde", PALETTE[BarStatus.DONE], "completato"),
    ("Rosso", PALETTE[BarStatus.BLOCKED], "bloccato, o in ritardo: finisce dopo la scadenza Jira o doveva già finire"),
    ("Blu", PALETTE[BarStatus.IN_PROGRESS], "in corso"),
    ("Grigio", PALETTE[BarStatus.TO_DO], "da fare"),
    ("Grigio chiaro", PALETTE[BarStatus.OUTSIDE_JIRA], "gruppo senza issue, o issue non più in Jira"),
)


def bar_status(task: PlanTask, issues: dict[str, JiraIssue], today: date, calendar: WorkCalendar) -> BarStatus:
    issue = task.issue
    if issue is None or issue.status.lower().startswith(GONE_FROM_JIRA):
        return BarStatus.OUTSIDE_JIRA
    if issue.is_done:
        return BarStatus.DONE
    if _is_blocked(issue, issues):
        return BarStatus.BLOCKED
    if task.start is not None:
        last_day = _last_day(task.start, task.duration, calendar)
        if last_day < today or (issue.due_date is not None and last_day > issue.due_date):
            return BarStatus.LATE
    if issue.status_category is StatusCategory.IN_PROGRESS:
        return BarStatus.IN_PROGRESS
    return BarStatus.TO_DO


def risk_reasons(task: PlanTask, today: date, calendar: WorkCalendar) -> list[str]:
    """Perché un task aperto è a rischio; lista vuota se non lo è (o se è chiuso o senza issue)."""
    issue = task.issue
    if issue is None or issue.is_done:
        return []
    reasons = []
    if task.estimate_source == EstimateSource.TO_ESTIMATE:
        reasons.append("da stimare: su Jira non c'è una stima, la durata di 1 giorno è provvisoria")
    if issue.due_date is not None and issue.due_date >= today:
        workdays = calendar.count(today, issue.due_date + timedelta(days=1))
        if workdays <= AT_RISK_WORKDAYS:
            when = "oggi" if workdays <= 1 else f"fra {workdays} giorni lavorativi, oggi compreso"
            reasons.append(f"scadenza Jira vicina: {issue.due_date.isoformat()} ({when})")
    return reasons


def risk_note(reasons: list[str], today: date) -> str:
    """Testo della nota del task, riconoscibile dalla prima riga (le versioni successive la potranno aggiornare)."""
    return "\n".join([f"{RISK_NOTE_TITLE} (calcolato il {today.isoformat()}):", *(f"- {r}" for r in reasons)])


def _is_blocked(issue: JiraIssue, issues: dict[str, JiraIssue]) -> bool:
    if any(word in issue.status.lower() for word in BLOCKED_STATUS_WORDS):
        return True
    if issue.status_category is not StatusCategory.IN_PROGRESS:
        return False  # da fare: il link «blocks» è la normale dipendenza fine-inizio, già nelle date
    return any(key in issues and not issues[key].is_done for key in issue.blocked_by)


def _last_day(start: date, duration: int, calendar: WorkCalendar) -> date:
    """Ultimo giorno lavorativo del task: in GanttProject la fine è esclusiva."""
    if duration <= 0:
        return start
    return calendar.previous_workday(calendar.add(start, duration))
