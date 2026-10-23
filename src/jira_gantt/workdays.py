"""Giorni lavorativi: dal lunedì al venerdì, festività nazionali italiane escluse.

Convenzione di GanttProject: un task che inizia il giorno `start` e dura `n` giorni lavorativi finisce
(fine esclusiva) il giorno lavorativo successivo all'ultimo giorno di lavoro.
"""

from collections.abc import Iterator
from datetime import date, timedelta

import holidays

WEEKEND = frozenset({5, 6})  # sabato, domenica


class WorkCalendar:
    def __init__(self) -> None:
        self._holidays = holidays.country_holidays("IT", language="it")

    def is_workday(self, day: date) -> bool:
        return day.weekday() not in WEEKEND and day not in self._holidays

    def next_workday(self, day: date) -> date:
        """Il giorno stesso se è lavorativo, altrimenti il primo lavorativo successivo."""
        while not self.is_workday(day):
            day += timedelta(days=1)
        return day

    def previous_workday(self, day: date) -> date:
        """Il primo giorno lavorativo strettamente precedente a `day`."""
        day -= timedelta(days=1)
        while not self.is_workday(day):
            day -= timedelta(days=1)
        return day

    def add(self, start: date, workdays: int) -> date:
        """Fine esclusiva di un task che parte da `start` (lavorativo) e dura `workdays` giorni."""
        day = self.next_workday(start)
        for _ in range(workdays):
            day = self.next_workday(day + timedelta(days=1))
        return day

    def subtract(self, end: date, workdays: int) -> date:
        """Inizio di un task di `workdays` giorni con fine esclusiva `end`."""
        day = end
        for _ in range(workdays):
            day = self.previous_workday(day)
        return day

    def count(self, start: date, end: date) -> int:
        """Giorni lavorativi nell'intervallo [start, end)."""
        return sum(1 for day in _days(start, end) if self.is_workday(day))

    def holidays_between(self, start: date, end: date) -> list[tuple[date, str]]:
        """Festività (non weekend) nell'intervallo [start, end], con il loro nome."""
        return [
            (day, str(self._holidays.get(day)))
            for day in _days(start, end + timedelta(days=1))
            if day in self._holidays
        ]


def _days(start: date, end: date) -> Iterator[date]:
    day = start
    while day < end:
        yield day
        day += timedelta(days=1)
