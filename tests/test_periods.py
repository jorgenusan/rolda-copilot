"""The code works out the dates, not the model."""

from datetime import date

import pytest

from copilot.periods import NAMED_PERIODS, InvalidPeriodError, Period, resolve

FRIDAY = date(2027, 1, 1)


@pytest.mark.parametrize(
    ("text", "first_day", "last_day"),
    [
        ("today", date(2027, 1, 1), date(2027, 1, 1)),
        ("yesterday", date(2026, 12, 31), date(2026, 12, 31)),
        ("tomorrow", date(2027, 1, 2), date(2027, 1, 2)),
        ("this_week", date(2026, 12, 28), date(2027, 1, 3)),
        ("last_week", date(2026, 12, 21), date(2026, 12, 27)),
        ("next_week", date(2027, 1, 4), date(2027, 1, 10)),
        ("this_month", date(2027, 1, 1), date(2027, 1, 31)),
        ("last_month", date(2026, 12, 1), date(2026, 12, 31)),
        ("2026-02-03", date(2026, 2, 3), date(2026, 2, 3)),
        ("2026-02-03/2026-03-04", date(2026, 2, 3), date(2026, 3, 4)),
    ],
)
def test_a_period_becomes_dates(text: str, first_day: date, last_day: date) -> None:
    """Names count from today, even across a new year."""
    assert resolve(text, FRIDAY) == Period(first_day, last_day)


def test_every_name_is_covered_above() -> None:
    """A name added later needs its case."""
    assert len(NAMED_PERIODS) == 8


@pytest.mark.parametrize(
    "text", ["", "last tuesday", "2026-02-30", "2026-03-04/2026-02-03", "2026-03-04/x", "2026-03-04/"]
)
def test_an_invalid_period_is_rejected(text: str) -> None:
    """The model gets an error it can correct, not an empty result."""
    with pytest.raises(InvalidPeriodError):
        resolve(text, FRIDAY)
