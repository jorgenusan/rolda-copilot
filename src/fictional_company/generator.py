"""Builds the company and, from the same decisions, its correct answers.

Each working day gets its outcome first (normal, open, long, missing...). The clock-ins and the hours both come from
that outcome, so the hours are never read back from the clock-ins: `tests/test_generator.py` does that independently.
"""

from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from enum import Enum, auto
from itertools import cycle
from random import Random
from zoneinfo import ZoneInfo

from fictional_company.answers import Answers, DayHours, LongDay, MissingDay, NegativeBalance, OpenDay
from fictional_company.models import (
    Absence,
    AbsenceKind,
    AbsenceStatus,
    Break,
    Company,
    Person,
    PublicHoliday,
    Schedule,
    ScheduledDay,
    Shift,
)
from fictional_company.staff import (
    CENTRO,
    NAMES,
    NATIONAL_HOLIDAYS,
    PUERTO,
    WORKPLACES,
    evening,
    morning,
    night,
    office,
    part_time,
)

HISTORY_DAYS = 91
UPCOMING_DAYS = 60

LONG_DAY_START = time(7)
LONG_DAY_SECONDS = 14 * 3600
FULL_DAY_SECONDS = 8 * 3600

# How many open days each person with open days has.
OPEN_DAYS_PER_PERSON = (2, 1, 1, 1, 1)
PEOPLE_WITH_A_MISSING_DAY = 5
PEOPLE_WITH_A_LONG_DAY = 4
PEOPLE_WHO_LEAVE_EARLY = 3

TIMEZONES = {workplace.id: ZoneInfo(workplace.timezone) for workplace in WORKPLACES}


class _Outcome(Enum):
    """What happens on a working day."""

    NORMAL = auto()
    LEFT_EARLY = auto()
    LONG = auto()
    OPEN = auto()
    MISSING = auto()


@dataclass(frozen=True, slots=True)
class _WorkingDay:
    """A day on which a person is expected to work."""

    person_id: str
    day: date
    scheduled: ScheduledDay


def generate(seed: int, reference_date: date) -> tuple[Company, Answers]:
    """Build the company and its correct answers.

    Args:
        seed (int): Decides everything random. The same seed and date always give the same result.
        reference_date (date): The company's "today". Clock-ins end the day before.

    Returns:
        tuple[Company, Answers]: The data the agent may read and the answers it is compared with.
    """
    rng = Random(seed)
    first_day = reference_date - timedelta(days=HISTORY_DAYS)
    people = _people(rng, first_day)
    holidays = _holidays(rng, first_day, reference_date)
    absences = _absences(rng, people, first_day, reference_date)
    working_days = _working_days(people, holidays, absences, first_day, reference_date)
    outcomes = _outcomes(rng, people, working_days)

    shifts: list[Shift] = []
    hours: list[DayHours] = []
    for working_day, outcome in zip(working_days, outcomes, strict=True):
        shift, worked_seconds = _work(rng, working_day, outcome)
        if shift is not None:
            shifts.append(shift)
        hours.append(
            DayHours(
                person_id=working_day.person_id,
                workplace_id=working_day.scheduled.workplace_id,
                day=working_day.day,
                expected_seconds=_expected_seconds(working_day.scheduled),
                worked_seconds=worked_seconds,
            )
        )

    company = Company(
        name="Conservas Marea",
        first_day=first_day,
        reference_date=reference_date,
        workplaces=WORKPLACES,
        holidays=holidays,
        people=people,
        shifts=tuple(sorted(shifts, key=lambda shift: (shift.started_at, shift.person_id))),
        absences=absences,
    )
    return company, _answers(outcomes, hours)


def _people(rng: Random, first_day: date) -> tuple[Person, ...]:
    """Hire 40 people: some work at two workplaces, some changed schedule and some joined during the history."""
    middle = first_day + timedelta(days=HISTORY_DAYS // 2)
    workplace_ids = cycle(workplace.id for workplace in WORKPLACES)

    def long_ago() -> date:
        return first_day - timedelta(days=rng.randint(100, 2000))

    histories: list[tuple[Schedule, ...]] = []
    histories += [(office(long_ago(), next(workplace_ids)),) for _ in range(9)]
    histories += [(office(long_ago(), CENTRO.id, PUERTO.id),) for _ in range(4)]
    histories += [(morning(long_ago(), next(workplace_ids)),) for _ in range(9)]
    histories += [(evening(long_ago(), next(workplace_ids)),) for _ in range(7)]
    histories += [(night(long_ago(), next(workplace_ids)),) for _ in range(4)]
    histories += [(part_time(long_ago(), next(workplace_ids)),) for _ in range(2)]
    for _ in range(3):
        workplace_id = next(workplace_ids)
        histories.append((office(long_ago(), workplace_id), part_time(middle, workplace_id)))
    histories += [(morning(middle, next(workplace_ids)),) for _ in range(2)]

    names = rng.sample(NAMES, len(histories))
    rng.shuffle(histories)
    return tuple(
        Person(id=f"E{number}", name=name, hired_on=schedules[0].valid_from, schedules=schedules)
        for number, (name, schedules) in enumerate(zip(names, histories, strict=True), start=1)
    )


def _holidays(rng: Random, first_day: date, reference_date: date) -> tuple[PublicHoliday, ...]:
    """List the national holidays with a fixed date, and one past local holiday per workplace."""
    last_day = reference_date + timedelta(days=UPCOMING_DAYS)
    national = {
        day: NATIONAL_HOLIDAYS[day.month, day.day]
        for day in _days(first_day, last_day)
        if (day.month, day.day) in NATIONAL_HOLIDAYS
    }
    candidates = [
        day for day in _days(first_day, reference_date - timedelta(days=1)) if day.weekday() < 5 and day not in national
    ]
    holidays = [
        PublicHoliday(workplace_id=workplace.id, day=day, name=name)
        for workplace in WORKPLACES
        for day, name in national.items()
    ]
    holidays += [
        PublicHoliday(workplace_id=workplace.id, day=day, name=f"{workplace.name} local holiday")
        for workplace, day in zip(WORKPLACES, rng.sample(candidates, len(WORKPLACES)), strict=True)
    ]
    return tuple(sorted(holidays, key=lambda holiday: (holiday.day, holiday.workplace_id)))


def _absences(rng: Random, people: tuple[Person, ...], first_day: date, reference_date: date) -> tuple[Absence, ...]:
    """Give some people one past absence and some one upcoming absence, the first of them starting next Monday."""
    vacation, sick_leave = AbsenceKind.VACATION, AbsenceKind.SICK_LEAVE
    approved, pending, rejected = AbsenceStatus.APPROVED, AbsenceStatus.PENDING, AbsenceStatus.REJECTED
    past = [(vacation, approved)] * 13 + [(sick_leave, approved)] * 3 + [(vacation, rejected)] * 3
    upcoming = [(vacation, approved)] * 6 + [(vacation, pending)] * 6
    next_monday = reference_date + timedelta(days=7 - reference_date.weekday())

    drafts: list[tuple[date, date, Person, AbsenceKind, AbsenceStatus]] = []
    for person, (kind, status) in zip(rng.sample(people, len(past)), past, strict=True):
        length = rng.randint(3, 10) if kind is vacation else rng.randint(2, 4)
        earliest = max(first_day, person.hired_on)
        latest = reference_date - timedelta(days=length)
        start = earliest + timedelta(days=rng.randint(0, (latest - earliest).days))
        drafts.append((start, start + timedelta(days=length - 1), person, kind, status))
    for index, (person, (kind, status)) in enumerate(zip(rng.sample(people, len(upcoming)), upcoming, strict=True)):
        start = next_monday if index == 0 else reference_date + timedelta(days=rng.randint(1, 40))
        drafts.append((start, start + timedelta(days=rng.randint(2, 9)), person, kind, status))

    drafts.sort(key=lambda draft: (draft[0], draft[2].id))
    return tuple(
        Absence(
            id=f"A{number}",
            person_id=person.id,
            kind=kind,
            status=status,
            first_day=start,
            last_day=end,
            reason=rng.choice(("Family trip", "Days left from last year", "Moving house", "Rest"))
            if kind is vacation
            else "Medical leave",
        )
        for number, (start, end, person, kind, status) in enumerate(drafts, start=1)
    )


def _working_days(
    people: tuple[Person, ...],
    holidays: tuple[PublicHoliday, ...],
    absences: tuple[Absence, ...],
    first_day: date,
    reference_date: date,
) -> list[_WorkingDay]:
    """List the past days each person is expected to work: scheduled, not a holiday and not on approved leave."""
    closed = {(holiday.workplace_id, holiday.day) for holiday in holidays}
    away = {
        (absence.person_id, day)
        for absence in absences
        if absence.status is AbsenceStatus.APPROVED
        for day in _days(absence.first_day, absence.last_day)
    }
    working_days = []
    for person in people:
        for day in _days(max(first_day, person.hired_on), reference_date - timedelta(days=1)):
            schedule = [schedule for schedule in person.schedules if schedule.valid_from <= day][-1]
            for scheduled in schedule.days:
                if (
                    scheduled.weekday == day.weekday()
                    and (scheduled.workplace_id, day) not in closed
                    and (person.id, day) not in away
                ):
                    working_days.append(_WorkingDay(person.id, day, scheduled))
    return working_days


def _outcomes(rng: Random, people: tuple[Person, ...], working_days: list[_WorkingDay]) -> list[_Outcome]:
    """Decide how each working day goes. A person has one kind of anomaly at most, so its effect is clear."""
    indexes_by_person: dict[str, list[int]] = defaultdict(list)
    for index, working_day in enumerate(working_days):
        indexes_by_person[working_day.person_id].append(index)

    def can_be_long(index: int) -> bool:
        scheduled = working_days[index].scheduled
        return _expected_seconds(scheduled) == FULL_DAY_SECONDS and scheduled.start <= time(9)

    outcomes = [_Outcome.NORMAL] * len(working_days)
    remaining = [person.id for person in rng.sample(people, len(people))]

    for _ in range(PEOPLE_WHO_LEAVE_EARLY):
        for index in indexes_by_person[remaining.pop()]:
            if rng.random() < 0.6:
                outcomes[index] = _Outcome.LEFT_EARLY
    for count in OPEN_DAYS_PER_PERSON:
        for index in rng.sample(indexes_by_person[remaining.pop()], count):
            outcomes[index] = _Outcome.OPEN
    for _ in range(PEOPLE_WITH_A_MISSING_DAY):
        outcomes[rng.choice(indexes_by_person[remaining.pop()])] = _Outcome.MISSING

    candidates = [[index for index in indexes_by_person[person_id] if can_be_long(index)] for person_id in remaining]
    for indexes in [indexes for indexes in candidates if indexes][:PEOPLE_WITH_A_LONG_DAY]:
        outcomes[rng.choice(indexes)] = _Outcome.LONG
    return outcomes


def _work(rng: Random, working_day: _WorkingDay, outcome: _Outcome) -> tuple[Shift | None, int]:
    """Turn a decided day into its clock-in and the seconds it counts as worked."""
    if outcome is _Outcome.MISSING:
        return None, 0

    scheduled = working_day.scheduled
    early = timedelta(seconds=rng.randint(0, 240))
    start = LONG_DAY_START if outcome is _Outcome.LONG else scheduled.start
    started_at = _instant(working_day, start) - early

    match outcome:
        case _Outcome.LONG:
            worked_seconds = LONG_DAY_SECONDS + rng.randint(0, 1200)
        case _Outcome.LEFT_EARLY:
            worked_seconds = _expected_seconds(scheduled) + early.seconds - rng.randint(1800, 3600)
        case _:
            worked_seconds = _expected_seconds(scheduled) + early.seconds + rng.randint(0, 300)

    breaks: tuple[Break, ...] = ()
    if scheduled.scheduled_break is not None:
        break_start = _instant(working_day, scheduled.scheduled_break.start) + timedelta(seconds=rng.randint(0, 600))
        breaks = (
            Break(
                started_at=break_start,
                ended_at=break_start + timedelta(minutes=scheduled.scheduled_break.minutes),
                paid=scheduled.scheduled_break.paid,
            ),
        )

    is_open = outcome is _Outcome.OPEN
    shift = Shift(
        person_id=working_day.person_id,
        workplace_id=scheduled.workplace_id,
        day=working_day.day,
        started_at=started_at,
        ended_at=None if is_open else started_at + timedelta(seconds=worked_seconds + _unpaid_seconds(scheduled)),
        breaks=breaks,
    )
    return shift, 0 if is_open else worked_seconds


def _answers(outcomes: list[_Outcome], hours: list[DayHours]) -> Answers:
    """Write down the correct answer of every decided anomaly, oldest first."""
    by_outcome: dict[_Outcome, list[DayHours]] = defaultdict(list)
    balances: dict[str, int] = defaultdict(int)
    for outcome, entry in sorted(
        zip(outcomes, hours, strict=True), key=lambda decided: (decided[1].day, decided[1].person_id)
    ):
        by_outcome[outcome].append(entry)
        balances[entry.person_id] += entry.worked_seconds - entry.expected_seconds

    return Answers(
        open_days=tuple(
            OpenDay(person_id=entry.person_id, workplace_id=entry.workplace_id, day=entry.day)
            for entry in by_outcome[_Outcome.OPEN]
        ),
        long_days=tuple(
            LongDay(
                person_id=entry.person_id,
                workplace_id=entry.workplace_id,
                day=entry.day,
                worked_seconds=entry.worked_seconds,
            )
            for entry in by_outcome[_Outcome.LONG]
        ),
        missing_days=tuple(
            MissingDay(person_id=entry.person_id, workplace_id=entry.workplace_id, day=entry.day)
            for entry in by_outcome[_Outcome.MISSING]
        ),
        negative_balances=tuple(
            NegativeBalance(person_id=person_id, balance_seconds=balance)
            for person_id, balance in sorted(balances.items(), key=lambda item: item[1])
            if balance < 0
        ),
        hours=tuple(hours),
    )


def _instant(working_day: _WorkingDay, wall_time: time) -> datetime:
    """Place a local time on the clock. In a night shift, a time before its start belongs to the next day."""
    scheduled = working_day.scheduled
    is_next_day = scheduled.end < scheduled.start and wall_time < scheduled.start
    day = working_day.day + timedelta(days=1) if is_next_day else working_day.day
    return datetime.combine(day, wall_time, TIMEZONES[scheduled.workplace_id]).astimezone(UTC)


def _expected_seconds(scheduled: ScheduledDay) -> int:
    """Return the scheduled time without the unpaid break."""
    start = timedelta(hours=scheduled.start.hour, minutes=scheduled.start.minute)
    end = timedelta(hours=scheduled.end.hour, minutes=scheduled.end.minute)
    return int((end - start).total_seconds()) % 86400 - _unpaid_seconds(scheduled)


def _unpaid_seconds(scheduled: ScheduledDay) -> int:
    """Return the length of the unpaid break, if any."""
    scheduled_break = scheduled.scheduled_break
    return 0 if scheduled_break is None or scheduled_break.paid else scheduled_break.minutes * 60


def _days(first: date, last: date) -> list[date]:
    """List the days between two dates, both included."""
    return [first + timedelta(days=offset) for offset in range((last - first).days + 1)]
