"""Lets the agent read the fictional company. It never sees the correct answers."""

from collections.abc import Mapping, Sequence
from datetime import date

from copilot.periods import Period
from copilot.team_data import OpenDay, UnknownValueError
from fictional_company.models import Company


class FictionalTeamData:
    """The fictional company as a source of data for the agent."""

    def __init__(self, company: Company) -> None:
        """Wrap a company."""
        self._company = company
        self._workplaces = {workplace.id: workplace.name for workplace in company.workplaces}

    @property
    def today(self) -> date:
        """The company's reference date."""
        return self._company.reference_date

    @property
    def names(self) -> Mapping[str, str]:
        """Each person's code and name."""
        return {person.id: person.name for person in self._company.people}

    @property
    def workplaces(self) -> Sequence[str]:
        """The names of the workplaces."""
        return tuple(self._workplaces.values())

    def find_open_days(self, *, person: str | None, workplace: str | None, period: Period | None) -> Sequence[OpenDay]:
        """List the past days still open, oldest first."""
        self._check(person, workplace)
        return [
            OpenDay(person=shift.person_id, workplace=self._workplaces[shift.workplace_id], day=shift.day)
            for shift in self._company.shifts
            if shift.ended_at is None
            and shift.day < self.today
            and person in (None, shift.person_id)
            and workplace in (None, self._workplaces[shift.workplace_id])
            and (period is None or shift.day in period)
        ]

    def _check(self, person: str | None, workplace: str | None) -> None:
        """Reject a person or a workplace that does not exist, instead of finding nothing."""
        if person is not None and person not in self.names:
            raise UnknownValueError(f"There is no person with the code {person!r}.")
        if workplace is not None and workplace not in self.workplaces:
            raise UnknownValueError(f"There is no workplace {workplace!r}. They are: {', '.join(self.workplaces)}.")
