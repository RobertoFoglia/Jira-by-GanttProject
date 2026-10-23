from datetime import date

import pytest

from jira_gantt.workdays import WorkCalendar


@pytest.fixture
def cal() -> WorkCalendar:
    return WorkCalendar()


def test_weekend_and_holidays_are_not_workdays(cal: WorkCalendar) -> None:
    assert not cal.is_workday(date(2026, 10, 24))  # Saturday
    assert not cal.is_workday(date(2026, 12, 25))  # Natale
    assert not cal.is_workday(date(2027, 3, 29))  # Pasquetta 2027
    assert cal.is_workday(date(2026, 10, 22))


def test_add_skips_weekend_and_holidays(cal: WorkCalendar) -> None:
    assert cal.add(date(2026, 10, 22), 2) == date(2026, 10, 26)  # Thu, Fri → exclusive end Monday
    assert cal.add(date(2026, 12, 24), 1) == date(2026, 12, 28)  # 25 Natale, 26 sabato
    assert cal.add(date(2027, 3, 26), 1) == date(2027, 3, 30)  # Pasquetta


def test_subtract_is_inverse_of_add(cal: WorkCalendar) -> None:
    start = date(2026, 12, 21)
    end = cal.add(start, 7)
    assert cal.subtract(end, 7) == start
    assert cal.count(start, end) == 7


def test_next_and_previous_workday(cal: WorkCalendar) -> None:
    assert cal.next_workday(date(2026, 10, 24)) == date(2026, 10, 26)
    assert cal.previous_workday(date(2026, 10, 26)) == date(2026, 10, 23)


def test_italian_holidays_have_english_names(cal: WorkCalendar) -> None:
    names = dict(cal.holidays_between(date(2026, 12, 1), date(2026, 12, 31)))
    assert date(2026, 12, 25) in names
    assert "Christmas" in names[date(2026, 12, 25)]
