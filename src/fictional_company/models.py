"""The company's data: what the agent's tools can read."""

from dataclasses import dataclass
from datetime import date, datetime, time

from copilot.team_data import AbsenceKind, AbsenceStatus


@dataclass(frozen=True, slots=True, kw_only=True)
class Workplace:
    """A place where people work, with its own time zone."""

    id: str
    name: str
    timezone: str


@dataclass(frozen=True, slots=True, kw_only=True)
class PublicHoliday:
    """A day off for everyone scheduled at a workplace."""

    workplace_id: str
    day: date
    name: str


@dataclass(frozen=True, slots=True, kw_only=True)
class ScheduledBreak:
    """A break in a schedule. A paid one counts as worked time."""

    start: time
    minutes: int
    paid: bool


@dataclass(frozen=True, slots=True, kw_only=True)
class ScheduledDay:
    """What a schedule expects on one weekday (0 is Monday). An end before the start is on the next day."""

    weekday: int
    workplace_id: str
    start: time
    end: time
    scheduled_break: ScheduledBreak | None


@dataclass(frozen=True, slots=True, kw_only=True)
class Schedule:
    """A weekly schedule, in force from a date until the next one starts."""

    valid_from: date
    days: tuple[ScheduledDay, ...]


@dataclass(frozen=True, slots=True, kw_only=True)
class Person:
    """An employee, with their schedules from oldest to newest."""

    id: str
    name: str
    hired_on: date
    schedules: tuple[Schedule, ...]


@dataclass(frozen=True, slots=True, kw_only=True)
class Break:
    """A break taken during a shift, without an end while it lasts. A paid one counts as worked time."""

    started_at: datetime
    ended_at: datetime | None
    paid: bool


@dataclass(frozen=True, slots=True, kw_only=True)
class Shift:
    """A clock-in and its clock-out, which is missing while the shift is open. `day` is the day it started."""

    person_id: str
    workplace_id: str
    day: date
    started_at: datetime
    ended_at: datetime | None
    breaks: tuple[Break, ...]


@dataclass(frozen=True, slots=True, kw_only=True)
class Absence:
    """Whole days away, both ends included."""

    id: str
    person_id: str
    kind: AbsenceKind
    status: AbsenceStatus
    first_day: date
    last_day: date
    reason: str


@dataclass(frozen=True, slots=True, kw_only=True)
class Note:
    """What an employee wrote about one of their days. It may explain it, or not."""

    person_id: str
    workplace_id: str
    day: date
    text: str


@dataclass(frozen=True, slots=True, kw_only=True)
class Company:
    """The whole company at one moment, `now`. Its history runs from `first_day` to the day before `reference_date`.

    `outsiders` are the names of those left out because the person asking cannot see them.
    """

    name: str
    first_day: date
    reference_date: date
    now: datetime
    workplaces: tuple[Workplace, ...]
    holidays: tuple[PublicHoliday, ...]
    people: tuple[Person, ...]
    shifts: tuple[Shift, ...]
    absences: tuple[Absence, ...]
    notes: tuple[Note, ...]
    outsiders: tuple[str, ...] = ()
