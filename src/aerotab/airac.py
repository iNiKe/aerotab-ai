"""AIRAC cycle arithmetic: 28-day cycles numbered from the first one starting in each year."""

from datetime import date, timedelta

EPOCH = date(2020, 1, 2)  # AIRAC 2001
PERIOD = timedelta(days=28)


def cycle_start(day: date) -> date:
    """Return the effective date of the AIRAC cycle in force on a UTC day."""
    return EPOCH + PERIOD * ((day - EPOCH) // PERIOD)


def cycle_id(day: date) -> str:
    """Return the four-digit identifier of the AIRAC cycle in force on a UTC day."""
    start = cycle_start(day)
    first = start
    while (first - PERIOD).year == start.year:
        first -= PERIOD
    return f"{start.year % 100:02d}{(start - first) // PERIOD + 1:02d}"


def cycle_period(day: date) -> tuple[date, date]:
    """Return the inclusive start and exclusive end of the cycle in force on a UTC day."""
    start = cycle_start(day)
    return start, start + PERIOD
