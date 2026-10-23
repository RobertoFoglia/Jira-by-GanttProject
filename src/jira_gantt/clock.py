"""L'ora corrente, in un solo punto: i test la sostituiscono."""

from datetime import date, datetime
from zoneinfo import ZoneInfo

ROME = ZoneInfo("Europe/Rome")


def now() -> datetime:
    return datetime.now(ROME)


def today() -> date:
    return now().date()
