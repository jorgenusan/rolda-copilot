"""Lets the agent read the fictional company and act on it. It never sees the correct answers."""

from collections import defaultdict
from collections.abc import Collection, Mapping, Sequence
from dataclasses import replace
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from copilot.periods import Period
from copilot.team_data import (
    LONG_DAY_SECONDS,
    Absence,
    AbsenceStatus,
    DayState,
    Hours,
    HoursSummary,
    IncompleteDays,
    PersonDay,
    PersonDayDetail,
    Presence,
    TeamOverview,
    UnknownValueError,
    WorkedDay,
)
from fictional_company.models import Company, Shift
from fictional_company.workdays import WorkingDay, expected_seconds, working_days, workplaces_during


class FictionalTeamData:
    """The fictional company as a source of data for the agent. What is done to it lasts as long as this object."""

    def __init__(self, company: Company) -> None:
        """Wrap a company."""
        self._company = company
        self._workplaces = {workplace.id: workplace.name for workplace in company.workplaces}
        self._zones = {workplace.id: ZoneInfo(workplace.timezone) for workplace in company.workplaces}
        self._shifts = {(shift.person_id, shift.day): shift for shift in company.shifts}
        self._notes: dict[tuple[str, date], list[str]] = defaultdict(list)
        for note in company.notes:
            self._notes[note.person_id, note.day].append(note.text)
        self._messages: dict[str, list[str]] = defaultdict(list)

    @property
    def today(self) -> date:
        """The company's reference date."""
        return self._company.reference_date

    @property
    def history(self) -> Period:
        """The days before the reference date."""
        return Period(self._company.first_day, self.today - timedelta(days=1))

    @property
    def names(self) -> Mapping[str, str]:
        """Each person's code and name."""
        return {person.id: person.name for person in self._company.people}

    @property
    def outsiders(self) -> Collection[str]:
        """The names of those left out of this company."""
        return self._company.outsiders

    @property
    def workplaces(self) -> Sequence[str]:
        """The names of the workplaces."""
        return tuple(self._workplaces.values())

    def team_overview(self, *, workplace: str | None) -> TeamOverview:
        """Tell where everyone is right now."""
        groups: dict[str, list[Presence]] = defaultdict(list)
        for working_day in self._working_days(None, workplace, Period(self.today, self.today)):
            scheduled = working_day.scheduled
            shift = self._shifts.get((working_day.person_id, self.today))
            local_now = self._local(self._company.now, scheduled.workplace_id)
            if shift is None:
                group, at = ("late" if scheduled.start <= local_now.time() else "expected_later"), scheduled.start
            else:
                break_start = next((taken.started_at for taken in shift.breaks if taken.ended_at is None), None)
                group = "working" if break_start is None else "on_break"
                at = self._local(break_start or shift.started_at, scheduled.workplace_id).time()
            groups[group].append(self._presence(working_day, at))
        away = self.list_absences(
            person=None,
            workplace=workplace,
            period=Period(self.today, self.today),
            status=AbsenceStatus.APPROVED,
        )
        return TeamOverview(
            now=self._local(self._company.now, self._zone_of(workplace)),
            working=groups["working"],
            on_break=groups["on_break"],
            late=groups["late"],
            expected_later=groups["expected_later"],
            away=away,
        )

    def find_incomplete_days(self, *, person: str | None, workplace: str | None, period: Period) -> IncompleteDays:
        """List the past days still open and the working days without any clock-in."""
        open_days, missing_days = [], []
        for working_day in self._working_days(person, workplace, period):
            shift = self._shifts.get((working_day.person_id, working_day.day))
            if shift is not None and shift.ended_at is not None:
                continue
            (missing_days if shift is None else open_days).append(
                PersonDay(
                    person=working_day.person_id,
                    workplace=self._workplaces[working_day.scheduled.workplace_id],
                    day=working_day.day,
                )
            )
        return IncompleteDays(
            open_days=sorted(open_days, key=lambda day: day.day),
            days_without_clock_in=sorted(missing_days, key=lambda day: day.day),
        )

    def hours_summary(self, *, person: str | None, workplace: str | None, period: Period) -> HoursSummary:
        """Add up the hours of a period. An open shift counts as no worked time."""
        by_person: dict[str, list[tuple[int, int]]] = defaultdict(list)
        by_workplace: dict[str, list[tuple[int, int]]] = defaultdict(list)
        long_days = []
        for working_day in self._working_days(person, workplace, period):
            shift = self._shifts.get((working_day.person_id, working_day.day))
            worked = _worked_seconds(shift)
            entry = (expected_seconds(working_day.scheduled), worked)
            workplace_name = self._workplaces[working_day.scheduled.workplace_id]
            by_person[working_day.person_id].append(entry)
            by_workplace[workplace_name].append(entry)
            day = WorkedDay(
                person=working_day.person_id, workplace=workplace_name, day=working_day.day, worked_seconds=worked
            )
            if worked >= LONG_DAY_SECONDS:
                long_days.append(day)
        return HoursSummary(
            people=_add_up(by_person),
            workplaces=_add_up(by_workplace),
            long_days=long_days,
        )

    def person_days(self, *, person: str, period: Period) -> Sequence[PersonDayDetail]:
        """List someone's past working days with all their details, oldest first."""
        details = []
        for working_day in self._working_days(person, None, period):
            scheduled = working_day.scheduled
            shift = self._shifts.get((person, working_day.day))
            state = DayState.NO_CLOCK_IN if shift is None else DayState.CLOSED if shift.ended_at else DayState.OPEN
            details.append(
                PersonDayDetail(
                    day=working_day.day,
                    workplace=self._workplaces[scheduled.workplace_id],
                    state=state,
                    scheduled_start=scheduled.start,
                    scheduled_end=scheduled.end,
                    clocked_in=self._local(shift.started_at, shift.workplace_id).time() if shift else None,
                    clocked_out=self._local(shift.ended_at, shift.workplace_id).time()
                    if shift and shift.ended_at
                    else None,
                    expected_seconds=expected_seconds(scheduled),
                    worked_seconds=_worked_seconds(shift),
                    notes=tuple(self._notes.get((person, working_day.day), ())),
                )
            )
        return details

    def list_absences(
        self, *, person: str | None, workplace: str | None, period: Period | None, status: AbsenceStatus | None
    ) -> Sequence[Absence]:
        """List the absences with at least one day in the period, by first day."""
        self._check(person, workplace)
        people = {employee.id: employee for employee in self._company.people}
        workplaces = {
            absence.id: tuple(
                self._workplaces[workplace_id]
                for workplace_id in workplaces_during(people[absence.person_id], absence.first_day, absence.last_day)
            )
            for absence in self._company.absences
        }
        return [
            Absence(
                request=absence.id,
                person=absence.person_id,
                workplaces=workplaces[absence.id],
                kind=absence.kind,
                status=absence.status,
                first_day=absence.first_day,
                last_day=absence.last_day,
                reason=absence.reason,
            )
            for absence in self._company.absences
            if person in (None, absence.person_id)
            and (workplace is None or workplace in workplaces[absence.id])
            and (period is None or (absence.first_day <= period.last_day and absence.last_day >= period.first_day))
            and status in (None, absence.status)
        ]

    def send_message(self, *, person: str, text: str) -> None:
        """Keep a message as sent. Nobody receives it."""
        self._check(person, None)
        self._messages[person].append(text)

    def messages_sent(self, *, person: str) -> Sequence[str]:
        """List the messages sent to an employee, oldest first."""
        return tuple(self._messages.get(person, ()))

    def decide_absence(self, *, request: str, status: AbsenceStatus) -> None:
        """Approve or reject an absence request."""
        absences = tuple(
            replace(absence, status=status) if absence.id == request else absence for absence in self._company.absences
        )
        self._company = replace(self._company, absences=absences)

    def _working_days(self, person: str | None, workplace: str | None, period: Period) -> list[WorkingDay]:
        """List the days people were expected to work."""
        self._check(person, workplace)
        people = [employee for employee in self._company.people if person in (None, employee.id)]
        days = working_days(people, self._company.holidays, self._company.absences, period.first_day, period.last_day)
        return [day for day in days if workplace in (None, self._workplaces[day.scheduled.workplace_id])]

    def _presence(self, working_day: WorkingDay, at: time) -> Presence:
        """Describe someone expected today."""
        return Presence(
            person=working_day.person_id, workplace=self._workplaces[working_day.scheduled.workplace_id], at=at
        )

    def _local(self, moment: datetime, workplace_id: str) -> datetime:
        """Return a moment as the clock on a workplace's wall shows it."""
        return moment.astimezone(self._zones[workplace_id])

    def _zone_of(self, workplace: str | None) -> str:
        """Choose whose clock to show: the workplace asked about, or the first one."""
        return next((key for key, name in self._workplaces.items() if name == workplace), next(iter(self._workplaces)))

    def _check(self, person: str | None, workplace: str | None) -> None:
        """Reject a person or a workplace that does not exist, instead of finding nothing."""
        if person is not None and person not in self.names:
            raise UnknownValueError(f"There is nobody called {person!r} on the team.")
        if workplace is not None and workplace not in self.workplaces:
            raise UnknownValueError(f"There is no workplace {workplace!r}. They are: {', '.join(self.workplaces)}.")


def _worked_seconds(shift: Shift | None) -> int:
    """Measure a shift without its unpaid breaks. An open or missing one counts as nothing."""
    if shift is None or shift.ended_at is None:
        return 0
    unpaid = sum(
        (taken.ended_at - taken.started_at for taken in shift.breaks if taken.ended_at and not taken.paid), timedelta()
    )
    return int((shift.ended_at - shift.started_at - unpaid).total_seconds())


def _add_up(entries: Mapping[str, Sequence[tuple[int, int]]]) -> list[Hours]:
    """Add the expected and worked time of each person or workplace."""
    return [
        Hours(
            name=name,
            expected_seconds=sum(expected for expected, _ in days),
            worked_seconds=sum(worked for _, worked in days),
        )
        for name, days in entries.items()
    ]
