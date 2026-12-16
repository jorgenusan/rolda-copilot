"""What happens when a person decides on a proposal. The model has no way in: this is called by the program."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum

from copilot.definitions import ToolError
from copilot.proposals import ABSENCE_ACTIONS, Action, Proposal
from copilot.team_data import AbsenceStatus, Team


class Result(StrEnum):
    """How a decision ended."""

    DONE = "done"
    TURNED_DOWN = "turned_down"
    FAILED = "failed"


@dataclass(frozen=True, slots=True, kw_only=True)
class Decision:
    """Who decided what, when, and what came of it. The reason is in the proposal."""

    proposal: Proposal
    by: str
    at: datetime
    result: Result
    detail: str


def decide(proposal: Proposal, *, approved: bool, by: str, team: Team, check: Callable[[Proposal], None]) -> Decision:
    """Carry out a proposal if the person approved it, and confirm it by reading the data again.

    Args:
        proposal (Proposal): The proposal exactly as the person saw it.
        approved (bool): Whether the person approved it.
        by (str): Who decided.
        team (Team): Where to act.
        check (Callable[[Proposal], None]): Raises `ToolError` if the data no longer supports the proposal.

    Returns:
        Decision: What to keep on record. If something went wrong, the detail says what.
    """
    if not approved:
        result, detail = Result.TURNED_DOWN, "Nothing was done."
    else:
        try:
            check(proposal)
            result, detail = _carry_out(proposal, team)
        except ToolError as error:
            result, detail = Result.FAILED, f"Nothing was done, because the data has changed. {error}"
    return Decision(proposal=proposal, by=by, at=datetime.now(UTC), result=result, detail=detail)


def _carry_out(proposal: Proposal, team: Team) -> tuple[Result, str]:
    """Act, and then report what the data says, not what was expected."""
    if proposal.action is Action.REVIEW_NOTE:
        return Result.DONE, "Noted. The day still has to be corrected in the app."

    if proposal.action in ABSENCE_ACTIONS and proposal.request:
        wanted = AbsenceStatus.APPROVED if proposal.action is Action.APPROVE_ABSENCE else AbsenceStatus.REJECTED
        team.decide_absence(request=proposal.request, status=wanted)
        absences = team.list_absences(person=proposal.person, workplace=None, period=None, status=None)
        status = next((absence.status for absence in absences if absence.request == proposal.request), None)
        return Result.DONE if status is wanted else Result.FAILED, f"The request is now {status}."

    message = proposal.message or ""
    before = list(team.messages_sent(person=proposal.person)).count(message)
    team.send_message(person=proposal.person, text=message)
    # Somebody else may be writing to the same person, so only this message counts.
    if list(team.messages_sent(person=proposal.person)).count(message) > before:
        return Result.DONE, "The message was sent."
    return Result.FAILED, "The message does not appear as sent."
