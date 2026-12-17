"""Closes a month without a model, to know what the model adds. It finds every problem, but cannot read a note."""

from collections.abc import Sequence
from datetime import date

from copilot.periods import Period
from copilot.proposals import SHORT_DAYS_FOR_A_TALK, Action, Proposal
from copilot.team_data import Absence, AbsenceStatus, PersonDay, TeamData


def close_with_fixed_rules(data: TeamData, period: Period) -> list[Proposal]:
    """Propose one thing for each problem, always the same one for each kind.

    Args:
        data (TeamData): The same data the agent reads.
        period (Period): The month.

    Returns:
        list[Proposal]: The proposals, without any text.
    """
    incomplete = data.find_incomplete_days(person=None, workplace=None, period=period)
    pending = data.list_absences(person=None, workplace=None, period=period, status=AbsenceStatus.PENDING)
    long_days = data.hours_summary(person=None, workplace=None, period=period).long_days

    proposals = [_proposal(Action.ASK_CLOCK_OUT, day.person, day=day.day) for day in incomplete.open_days]
    proposals += [_proposal(Action.ASK_LONG_DAY, day.person, day=day.day) for day in long_days]
    requests: dict[str, Absence] = {}
    for day in incomplete.days_without_clock_in:
        if request := _request_for(day, pending):
            requests[request.request] = request
        else:
            proposals.append(_proposal(Action.ASK_MISSING_DAY, day.person, day=day.day))
    proposals += [_proposal(Action.APPROVE_ABSENCE, a.person, request=a.request) for a in requests.values()]
    for person in data.names:
        if sum(day.is_short for day in data.person_days(person=person, period=period)) >= SHORT_DAYS_FOR_A_TALK:
            proposals.append(_proposal(Action.TALK_ABOUT_HOURS, person))
    return proposals


def _request_for(day: PersonDay, pending: Sequence[Absence]) -> Absence | None:
    """Find the pending request that covers a day."""
    return next((a for a in pending if a.person == day.person and a.first_day <= day.day <= a.last_day), None)


def _proposal(action: Action, person: str, *, day: date | None = None, request: str | None = None) -> Proposal:
    """Build a proposal without any text."""
    return Proposal(id="", action=action, person=person, day=day, request=request, reason="", message=None)
