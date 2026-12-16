"""Which days each person is expected to work, and for how long."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, timedelta

from copilot.team_data import AbsenceStatus
from fictional_company.models import Absence, Person, PublicHoliday, ScheduledDay


@dataclass(frozen=True, slots=True)
class WorkingDay:
    """A day on which a person is expected to work."""

    person_id: str
    day: date
    scheduled: ScheduledDay


def working_days(
    people: Iterable[Person],
    holidays: Iterable[PublicHoliday],
    absences: Iterable[Absence],
    first_day: date,
    last_day: date,
) -> list[WorkingDay]:
    """List the days each person is expected to work: scheduled, not a holiday and not on approved leave.

    Args:
        people (Iterable[Person]): Whose days to list.
        holidays (Iterable[PublicHoliday]): The public holidays of every workplace.
        absences (Iterable[Absence]): Every absence. Only the approved ones count.
        first_day (date): The first day to look at.
        last_day (date): The last day to look at, included.

    Returns:
        list[WorkingDay]: The days, person by person and oldest first.
    """
    closed = {(holiday.workplace_id, holiday.day) for holiday in holidays}
    away = {
        (absence.person_id, day)
        for absence in absences
        if absence.status is AbsenceStatus.APPROVED
        for day in days_between(absence.first_day, absence.last_day)
    }
    return [
        WorkingDay(person.id, day, scheduled)
        for person in people
        for day in days_between(max(first_day, person.hired_on), last_day)
        for scheduled in _scheduled_on(person, day)
        if (scheduled.workplace_id, day) not in closed and (person.id, day) not in away
    ]


def workplaces_during(person: Person, first_day: date, last_day: date) -> tuple[str, ...]:
    """List where someone is scheduled on some days, or everywhere they work if they are all days off."""
    scheduled = [
        entry.workplace_id for day in days_between(first_day, last_day) for entry in _scheduled_on(person, day)
    ]
    return tuple(dict.fromkeys(scheduled or [entry.workplace_id for entry in person.schedules[-1].days]))


def expected_seconds(scheduled: ScheduledDay) -> int:
    """Return the scheduled time without the unpaid break."""
    start = timedelta(hours=scheduled.start.hour, minutes=scheduled.start.minute)
    end = timedelta(hours=scheduled.end.hour, minutes=scheduled.end.minute)
    return int((end - start).total_seconds()) % 86400 - unpaid_seconds(scheduled)


def unpaid_seconds(scheduled: ScheduledDay) -> int:
    """Return the length of the unpaid break, if any."""
    scheduled_break = scheduled.scheduled_break
    return 0 if scheduled_break is None or scheduled_break.paid else scheduled_break.minutes * 60


def days_between(first: date, last: date) -> list[date]:
    """List the days between two dates, both included."""
    return [first + timedelta(days=offset) for offset in range((last - first).days + 1)]


def _scheduled_on(person: Person, day: date) -> list[ScheduledDay]:
    """Return what the schedule in force asks for on a day: one entry or none."""
    schedule = [schedule for schedule in person.schedules if schedule.valid_from <= day][-1]
    return [scheduled for scheduled in schedule.days if scheduled.weekday == day.weekday()]
