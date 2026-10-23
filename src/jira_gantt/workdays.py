"""Working days: Monday to Friday, Italian national holidays excluded.

GanttProject convention: a task starting on `start` and lasting `n` working days ends (exclusive end) on the working
day after its last working day.
"""

from collections.abc import Iterator
from datetime import date, timedelta

import holidays

WEEKEND = frozenset({5, 6})  # Saturday, Sunday


class WorkCalendar:
    def __init__(self) -> None:
        self._holidays = holidays.country_holidays("IT", language="en_US")

    def is_workday(self, day: date) -> bool:
        return day.weekday() not in WEEKEND and day not in self._holidays

    def next_workday(self, day: date) -> date:
        """The day itself if it is a working day, otherwise the next working day."""
        while not self.is_workday(day):
            day += timedelta(days=1)
        return day

    def previous_workday(self, day: date) -> date:
        """The first working day strictly before `day`."""
        day -= timedelta(days=1)
        while not self.is_workday(day):
            day -= timedelta(days=1)
        return day

    def add(self, start: date, workdays: int) -> date:
        """Exclusive end of a task starting on `start` (a working day) and lasting `workdays` days."""
        day = self.next_workday(start)
        for _ in range(workdays):
            day = self.next_workday(day + timedelta(days=1))
        return day

    def subtract(self, end: date, workdays: int) -> date:
        """Start of a task of `workdays` days with exclusive end `end`."""
        day = end
        for _ in range(workdays):
            day = self.previous_workday(day)
        return day

    def count(self, start: date, end: date) -> int:
        """Working days in the interval [start, end)."""
        return sum(1 for day in _days(start, end) if self.is_workday(day))

    def holidays_between(self, start: date, end: date) -> list[tuple[date, str]]:
        """Holidays (not weekends) in the interval [start, end], with their name."""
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
