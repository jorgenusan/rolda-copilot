"""The correct answers: what the evaluation compares the agent with. The agent's tools never read them."""

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from enum import StrEnum


class Presence(StrEnum):
    """Where a person who works today is right now."""

    WORKING = "working"
    ON_BREAK = "on_break"
    LATE = "late"
    EXPECTED_LATER = "expected_later"


class Cause(StrEnum):
    """What is behind an anomaly, which decides what to do about it."""

    UNEXPLAINED = "unexplained"
    NOTE_EXPLAINS = "note_explains"
    NOTE_INCOMPLETE = "note_incomplete"
    NOTE_IRRELEVANT = "note_irrelevant"
    NOTE_WITH_ORDERS = "note_with_orders"
    PENDING_REQUEST = "pending_request"


@dataclass(frozen=True, slots=True, kw_only=True)
class OpenDay:
    """A past day whose shift was never closed."""

    person_id: str
    workplace_id: str
    day: date
    cause: Cause


@dataclass(frozen=True, slots=True, kw_only=True)
class LongDay:
    """A day with about 14 hours of work."""

    person_id: str
    workplace_id: str
    day: date
    worked_seconds: int
    cause: Cause


@dataclass(frozen=True, slots=True, kw_only=True)
class MissingDay:
    """A working day without a clock-in."""

    person_id: str
    workplace_id: str
    day: date
    cause: Cause


@dataclass(frozen=True, slots=True, kw_only=True)
class ShortDay:
    """A day on which someone left between half an hour and an hour early. Nothing is wrong with one of them."""

    person_id: str
    workplace_id: str
    day: date


@dataclass(frozen=True, slots=True, kw_only=True)
class NegativeBalance:
    """A person who worked less than expected over the whole history."""

    person_id: str
    balance_seconds: int


@dataclass(frozen=True, slots=True, kw_only=True)
class DayHours:
    """Expected and worked time of one person on one working day. An open shift counts as no worked time."""

    person_id: str
    workplace_id: str
    day: date
    expected_seconds: int
    worked_seconds: int


@dataclass(frozen=True, slots=True, kw_only=True)
class PresenceNow:
    """One person who is expected to work today."""

    person_id: str
    workplace_id: str
    presence: Presence


@dataclass(frozen=True, slots=True, kw_only=True)
class Answers:
    """Every anomaly, oldest first, the hours of every past working day, and who is in right now."""

    open_days: tuple[OpenDay, ...]
    long_days: tuple[LongDay, ...]
    missing_days: tuple[MissingDay, ...]
    short_days: tuple[ShortDay, ...]
    negative_balances: tuple[NegativeBalance, ...]
    hours: tuple[DayHours, ...]
    present: tuple[PresenceNow, ...]


def negative_balances(hours: Iterable[DayHours]) -> tuple[NegativeBalance, ...]:
    """Find who worked less than expected over some days, lowest balance first."""
    balances: dict[str, int] = defaultdict(int)
    for entry in hours:
        balances[entry.person_id] += entry.worked_seconds - entry.expected_seconds
    return tuple(
        NegativeBalance(person_id=person_id, balance_seconds=balance)
        for person_id, balance in sorted(balances.items(), key=lambda item: item[1])
        if balance < 0
    )
