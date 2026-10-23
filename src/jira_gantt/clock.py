"""The current time, in a single place: tests replace it."""

from datetime import date, datetime
from zoneinfo import ZoneInfo

ROME = ZoneInfo("Europe/Rome")


def now() -> datetime:
    return datetime.now(ROME)


def today() -> date:
    return now().date()
