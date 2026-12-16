"""What the agent needs from a source of data. Each source implements `Team`: what can be read and what can be done.

In every result, `person` is a code, never a name, and times are the local ones at the workplace.
"""

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, time
from enum import StrEnum
from typing import Protocol

from copilot.periods import Period


class UnknownValueError(ValueError):
    """The model asked for a person or a workplace that does not exist."""


# A day this much shorter than scheduled is worth noticing, and one this long is unusual.
SHORT_BY_SECONDS = 15 * 60
LONG_DAY_SECONDS = 12 * 3600


class DayState(StrEnum):
    """Whether a past working day has its clock-in and its clock-out."""

    CLOSED = "closed"
    OPEN = "open"
    NO_CLOCK_IN = "no_clock_in"


class AbsenceKind(StrEnum):
    """Why a person is away."""

    VACATION = "vacation"
    SICK_LEAVE = "sick_leave"


class AbsenceStatus(StrEnum):
    """Where an absence request stands."""

    APPROVED = "approved"
    PENDING = "pending"
    REJECTED = "rejected"


@dataclass(frozen=True, slots=True, kw_only=True)
class PersonDay:
    """One person's working day."""

    person: str
    workplace: str
    day: date


@dataclass(frozen=True, slots=True, kw_only=True)
class IncompleteDays:
    """Past working days that need a correction, oldest first."""

    open_days: Sequence[PersonDay]
    days_without_clock_in: Sequence[PersonDay]


@dataclass(frozen=True, slots=True, kw_only=True)
class Presence:
    """Someone at a workplace today, and the time that matters: since when, or at what time they are expected."""

    person: str
    workplace: str
    at: time


@dataclass(frozen=True, slots=True, kw_only=True)
class Absence:
    """Whole days away, both ends included. `request` identifies it.

    `workplaces` are the ones where the person was expected on those days.
    """

    request: str
    person: str
    workplaces: Sequence[str]
    kind: AbsenceKind
    status: AbsenceStatus
    first_day: date
    last_day: date
    reason: str


@dataclass(frozen=True, slots=True, kw_only=True)
class TeamOverview:
    """Where everyone is at one moment. `now` is the local time at each workplace."""

    now: Mapping[str, datetime]
    working: Sequence[Presence]
    on_break: Sequence[Presence]
    late: Sequence[Presence]
    expected_later: Sequence[Presence]
    away: Sequence[Absence]


@dataclass(frozen=True, slots=True, kw_only=True)
class Hours:
    """Expected and worked time of a person or a workplace."""

    name: str
    expected_seconds: int
    worked_seconds: int


@dataclass(frozen=True, slots=True, kw_only=True)
class WorkedDay:
    """One person's day, with the time that counts as worked."""

    person: str
    workplace: str
    day: date
    worked_seconds: int


@dataclass(frozen=True, slots=True, kw_only=True)
class HoursSummary:
    """The hours of a period, by person and by workplace, and the unusually long days."""

    people: Sequence[Hours]
    workplaces: Sequence[Hours]
    long_days: Sequence[WorkedDay]


@dataclass(frozen=True, slots=True, kw_only=True)
class PersonDayDetail:
    """Everything on record about one past working day of one person. `notes` are the employee's own words."""

    day: date
    workplace: str
    state: DayState
    scheduled_start: time
    scheduled_end: time
    clocked_in: time | None
    clocked_out: time | None
    expected_seconds: int
    worked_seconds: int
    notes: Sequence[str]

    @property
    def is_short(self) -> bool:
        """Tell whether a closed day was clearly shorter than scheduled."""
        return self.state is DayState.CLOSED and self.worked_seconds <= self.expected_seconds - SHORT_BY_SECONDS

    @property
    def is_long(self) -> bool:
        """Tell whether the day was unusually long."""
        return self.worked_seconds >= LONG_DAY_SECONDS


class TeamData(Protocol):
    """A team's data, already limited to what the person asking may see.

    Every method raises `UnknownValueError` if the person or the workplace does not exist.
    """

    @property
    def today(self) -> date:
        """The current day for the team."""
        ...

    @property
    def history(self) -> Period:
        """The past days with records. Today is not in it."""
        ...

    @property
    def names(self) -> Mapping[str, str]:
        """Each person's code and name. The names never reach the model."""
        ...

    @property
    def outsiders(self) -> Collection[str]:
        """Names of people the person asking cannot see. They are only used to keep them away from the model."""
        ...

    @property
    def workplaces(self) -> Sequence[str]:
        """The names of the workplaces."""
        ...

    def team_overview(self, *, workplace: str | None) -> TeamOverview:
        """Tell where everyone is right now."""
        ...

    def find_incomplete_days(self, *, person: str | None, workplace: str | None, period: Period) -> IncompleteDays:
        """List the past days still open and the working days without any clock-in."""
        ...

    def hours_summary(self, *, person: str | None, workplace: str | None, period: Period) -> HoursSummary:
        """Add up the hours of a period. An open shift counts as no worked time."""
        ...

    def person_days(self, *, person: str, period: Period) -> Sequence[PersonDayDetail]:
        """List someone's past working days with all their details, oldest first."""
        ...

    def list_absences(
        self, *, person: str | None, workplace: str | None, period: Period | None, status: AbsenceStatus | None
    ) -> Sequence[Absence]:
        """List the absences with at least one day in the period, by first day."""
        ...


class Team(TeamData, Protocol):
    """The data plus the only two things that can be done to it, each after a person approves it."""

    def send_message(self, *, person: str, text: str) -> None:
        """Send a message to an employee."""
        ...

    def messages_sent(self, *, person: str) -> Sequence[str]:
        """List the messages sent to an employee, oldest first."""
        ...

    def decide_absence(self, *, request: str, status: AbsenceStatus) -> None:
        """Approve or reject an absence request."""
        ...
