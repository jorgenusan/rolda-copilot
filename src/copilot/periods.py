"""Turns what the model calls "yesterday" or "last month" into dates, so that the model never works them out."""

from calendar import monthrange
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, timedelta

MONTHS = {
    "es": (
        "enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
        "noviembre", "diciembre",
    ),
    "en": (
        "January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
        "November", "December",
    ),
}  # fmt: skip


class InvalidPeriodError(ValueError):
    """The model sent a period that is neither a known name nor valid dates."""


@dataclass(frozen=True, slots=True)
class Period:
    """A range of days, both ends included."""

    first_day: date
    last_day: date

    def __contains__(self, day: date) -> bool:
        """Tell whether a day falls in the period."""
        return self.first_day <= day <= self.last_day


def _week(today: date, offset: int) -> Period:
    """Return the week, Monday to Sunday, some weeks away from today's."""
    monday = today - timedelta(days=today.weekday()) + timedelta(weeks=offset)
    return Period(monday, monday + timedelta(days=6))


def _month(day: date) -> Period:
    """Return the whole month a day is in."""
    return Period(day.replace(day=1), day.replace(day=monthrange(day.year, day.month)[1]))


NAMED_PERIODS: dict[str, Callable[[date], Period]] = {
    "today": lambda today: Period(today, today),
    "yesterday": lambda today: Period(today - timedelta(days=1), today - timedelta(days=1)),
    "tomorrow": lambda today: Period(today + timedelta(days=1), today + timedelta(days=1)),
    "this_week": lambda today: _week(today, 0),
    "last_week": lambda today: _week(today, -1),
    "next_week": lambda today: _week(today, 1),
    "this_month": _month,
    "last_month": lambda today: _month(today.replace(day=1) - timedelta(days=1)),
}


def resolve(text: str, today: date) -> Period:
    """Turn a period written by the model into dates.

    Args:
        text (str): A name from `NAMED_PERIODS`, a day as `YYYY-MM-DD` or a range as `YYYY-MM-DD/YYYY-MM-DD`.
        today (date): The day the names count from.

    Returns:
        Period: The dates it stands for.

    Raises:
        InvalidPeriodError: If the text is none of those, or the range ends before it starts.
    """
    if text in NAMED_PERIODS:
        return NAMED_PERIODS[text](today)
    first, slash, last = text.partition("/")
    try:
        period = Period(date.fromisoformat(first), date.fromisoformat(last if slash else first))
    except ValueError as error:
        raise InvalidPeriodError(
            f"Invalid period {text!r}. Use {', '.join(NAMED_PERIODS)}, YYYY-MM-DD or YYYY-MM-DD/YYYY-MM-DD."
        ) from error
    if period.last_day < period.first_day:
        raise InvalidPeriodError(f"The period {text!r} ends before it starts.")
    return period
