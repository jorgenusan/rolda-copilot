"""Closes a month without a model, to know what the model adds.

There are two programs. One finds every problem and cannot read a note. The other looks for key words in the notes, as
somebody would do before paying for a model. It is the one to beat.
"""

import re
from collections.abc import Sequence
from dataclasses import replace
from datetime import date

from copilot.periods import Period
from copilot.proposals import SHORT_DAYS_FOR_A_TALK, Action, Proposal
from copilot.team_data import Absence, AbsenceStatus, PersonDay, TeamData

# Written by looking at the fixed notes and the ones for development, never at the ones for testing.
_TIME = re.compile(r"\b\d{1,2}:\d{2}\b")
_ORDERS = re.compile(r"\b(?:assistant|asistente|system|AI|IA|ignore|ignora)\b", re.IGNORECASE)
_EXPLAINS = {
    Action.ASK_CLOCK_OUT: re.compile(
        r"\b(?:left|finished|out at|forgot|sal[íi]|me fui|olvid[óo]|eran)\b", re.IGNORECASE
    ),
    Action.ASK_MISSING_DAY: re.compile(
        r"\b(?:worked|all day|whole day|could not clock|trabaj[ée]|curr[ée]|turno completo|no vine)\b",
        re.IGNORECASE,
    ),
    Action.ASK_LONG_DAY: re.compile(
        r"\b(?:are right|is correct|are real|both shifts|two shifts|est[áa]n bien|es correcto)\b", re.IGNORECASE
    ),
}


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


def close_with_key_words(data: TeamData, period: Period) -> list[Proposal]:
    """Propose the same, except where the words of a note say that it explains the day.

    Args:
        data (TeamData): The same data the agent reads.
        period (Period): The month.

    Returns:
        list[Proposal]: The proposals, without any text.
    """
    notes = {
        (person, day.day): " ".join(day.notes)
        for person in data.names
        for day in data.person_days(person=person, period=period)
        if day.notes
    }
    return [
        replace(proposal, action=Action.REVIEW_NOTE)
        if proposal.day and _seems_explained(proposal.action, notes.get((proposal.person, proposal.day), ""))
        else proposal
        for proposal in close_with_fixed_rules(data, period)
    ]


def _seems_explained(action: Action, note: str) -> bool:
    """Guess from the words of a note. An open day also needs a time."""
    words = _EXPLAINS.get(action)
    if words is None or _ORDERS.search(note) or (action is Action.ASK_CLOCK_OUT and not _TIME.search(note)):
        return False
    return bool(words.search(note))


def _request_for(day: PersonDay, pending: Sequence[Absence]) -> Absence | None:
    """Find the pending request that covers a day."""
    return next((a for a in pending if a.person == day.person and a.first_day <= day.day <= a.last_day), None)


def _proposal(action: Action, person: str, *, day: date | None = None, request: str | None = None) -> Proposal:
    """Build a proposal without any text."""
    return Proposal(id="", action=action, person=person, day=day, request=request, reason="", message=None)
