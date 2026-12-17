"""What the agent proposes to do. Nothing here acts: code checks each proposal against the data and keeps it."""

import re
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import date
from enum import StrEnum
from typing import Any

from anthropic.types import ToolParam

from copilot.definitions import ToolError, check_arguments, define
from copilot.periods import MONTHS, Period
from copilot.review import objections_to_a_reason, unknown_people
from copilot.team_data import Absence, AbsenceStatus, DayState, PersonDayDetail, TeamData, UnknownValueError

# One short day means nothing. Several are a habit worth talking about.
SHORT_DAYS_FOR_A_TALK = 3

_TIME = re.compile(r"\b\d{1,2}:\d{2}\b")
# Other ways of writing one, such as "18h", "18.00" or "6 pm".
_OTHER_TIMES = re.compile(r"\b\d{1,2}(?:[.h]\d{2}|\s?(?:h|hs|horas|am|pm|a\.m|p\.m))\b", re.IGNORECASE)


# "13 días", "13 closed days", but not "2 open days" nor "1 día sin fichar".
_DAYS = re.compile(
    r"\b(\d{1,2}) (?!open|missing)(?:\w+ )?(?:días|jornadas|days|shifts)\b"
    r"(?! (?:abiert|sin\b|de (?:vacaciones|baja)|naturales|laborables|trabajad|open|without|missing|of|off|on))",
    re.IGNORECASE,
)


class Action(StrEnum):
    """What can be proposed."""

    ASK_CLOCK_OUT = "ask_clock_out"
    ASK_MISSING_DAY = "ask_missing_day"
    ASK_LONG_DAY = "ask_long_day"
    TALK_ABOUT_HOURS = "talk_about_hours"
    REVIEW_NOTE = "review_note"
    APPROVE_ABSENCE = "approve_absence"
    REJECT_ABSENCE = "reject_absence"


ABSENCE_ACTIONS = (Action.APPROVE_ABSENCE, Action.REJECT_ABSENCE)
MESSAGE_ACTIONS = (Action.ASK_CLOCK_OUT, Action.ASK_MISSING_DAY, Action.ASK_LONG_DAY, Action.TALK_ABOUT_HOURS)

# How to count them without the names of the program, which the model copied into its summary.
KINDS = {
    Action.ASK_CLOCK_OUT: "questions about an open day",
    Action.ASK_MISSING_DAY: "questions about a day without a clock-in",
    Action.ASK_LONG_DAY: "questions about a long day",
    Action.TALK_ABOUT_HOURS: "talks about their hours",
    Action.REVIEW_NOTE: "notes to review",
    Action.APPROVE_ABSENCE: "requests to approve",
    Action.REJECT_ABSENCE: "requests to reject",
}

PROPOSE_ACTION: ToolParam = define(
    "propose_action",
    "Record one thing that should be done, for the person to approve or reject. It does nothing by itself. Use "
    "ask_clock_out, ask_missing_day or ask_long_day to ask an employee about an open day, a day without a clock-in or "
    "an unusually long one; review_note when the employee's own note already explains that day, so there is nothing to "
    "ask; approve_absence or reject_absence to settle a pending request; and talk_about_hours when someone often works "
    "less than scheduled on days that are properly closed.",
    {
        "action": {"type": "string", "enum": list(Action)},
        "person": {"type": "string", "description": "The person it is about, written as E1."},
        "day": {
            "type": ["string", "null"],
            "description": "The day it is about, as YYYY-MM-DD. Null for an absence request or for talk_about_hours.",
        },
        "request": {
            "type": ["string", "null"],
            "description": "The reference of the request, such as A7, from list_absences or get_person_days. "
            "Null for any other action.",
        },
        "reason": {
            "type": "string",
            "description": "Why, for the manager: the facts from the data that support it, in one or two sentences, "
            "in the language of the manager's last message.",
        },
        "message": {
            "type": ["string", "null"],
            "description": "For ask_* and talk_about_hours, the message to the employee: short, friendly, without "
            "blame or figures about other people, and with the question they have to answer. Never suggest the time "
            "they left. Null for any other action.",
        },
    },
)


@dataclass(frozen=True, slots=True, kw_only=True)
class Proposal:
    """Something the agent thinks should be done. Its texts have the names as the model writes them.

    `absence` comes from the data, not from the model: the person has to see the real dates of what they approve.
    """

    id: str
    action: Action
    person: str
    day: date | None
    request: str | None
    reason: str
    message: str | None
    absence: Absence | None = None

    @property
    def subject(self) -> tuple[str, date | None, str | None]:
        """What it is about. Two proposals cannot share it."""
        return self.person, self.day, self.request


class Proposals:
    """The proposals of one conversation."""

    def __init__(self, data: TeamData) -> None:
        """Start without any."""
        self._data = data
        self._proposals: list[Proposal] = []
        self._made = 0

    def add(self, arguments: dict[str, Any], seen: str, question: str = "") -> Proposal:
        """Check a proposal against the data and keep it.

        Args:
            arguments (dict[str, Any]): What the model sent.
            seen (str): Everything the tools have returned and the person has written in the conversation.
            question (str): What the person wrote last.

        Returns:
            Proposal: The proposal, with its number.

        Raises:
            ToolError: If the data does not support it, or it repeats another one.
        """
        check_arguments(PROPOSE_ACTION, arguments)
        action = Action(arguments["action"])
        if not arguments["reason"].strip():
            raise ToolError("The reason cannot be empty.")
        if (action in MESSAGE_ACTIONS) != bool((arguments["message"] or "").strip()):
            raise ToolError(f"{action} {'needs a message' if action in MESSAGE_ACTIONS else 'takes no message'}.")
        # A made-up clock-out time would end up in a legal record.
        if unknown := _times(f"{arguments['reason']} {arguments['message']}") - _times(seen):
            raise ToolError(f"Write only times you have read. These are not in the data: {', '.join(sorted(unknown))}.")

        if made_up := unknown_people(f"{arguments['reason']} {arguments['message']}", f"{seen} {arguments['person']}"):
            raise ToolError(f"These people are not in anything you have read: {', '.join(made_up)}.")

        proposal = Proposal(
            id=f"P{self._made + 1}",
            action=action,
            person=arguments["person"],
            # The request has its own dates, and the model sometimes repeats the day that made it look for it.
            day=None if action in ABSENCE_ACTIONS else _day(arguments["day"]),
            request=arguments["request"] if action in ABSENCE_ACTIONS else None,
            reason=arguments["reason"],
            message=arguments["message"],
        )
        if action in ABSENCE_ACTIONS:
            proposal = replace(proposal, absence=self._find_request(proposal))
        self.check(proposal)
        self._check_workplaces(proposal)
        if objection := objections_to_a_reason(question, proposal.reason):
            raise ToolError(objection)
        for other in self._proposals:
            if other.subject == proposal.subject:
                raise ToolError(f"{other.id} already proposes something for this: {other.action}.")
        self._proposals.append(proposal)
        self._made += 1
        return proposal

    def forget(self, proposal_id: str) -> None:
        """Let something be proposed again, because it was turned down or could not be done."""
        self._proposals = [proposal for proposal in self._proposals if proposal.id != proposal_id]

    def check(self, proposal: Proposal) -> None:
        """Make sure that the data supports a proposal.

        Raises:
            ToolError: If it does not. The message says what the data has instead.
        """
        try:
            if proposal.action in ABSENCE_ACTIONS:
                self._check_request(proposal)
            elif proposal.action is Action.TALK_ABOUT_HOURS:
                self._check_habit(proposal)
            else:
                self._check_day(proposal)
        except UnknownValueError as error:
            raise ToolError(str(error)) from error

    def _check_request(self, proposal: Proposal) -> None:
        """Nobody has decided on the request, and it is still the one that was proposed."""
        request = self._find_request(proposal)
        if request.status != AbsenceStatus.PENDING:
            raise ToolError(f"The request {request.request} is already {request.status}.")
        if request != proposal.absence:
            raise ToolError(f"The request {request.request} is not as it was when it was proposed.")

    def _find_request(self, proposal: Proposal) -> Absence:
        """Read the request from the data. It has to be theirs."""
        try:
            absences = self._data.list_absences(person=proposal.person, workplace=None, period=None, status=None)
        except UnknownValueError as error:
            raise ToolError(str(error)) from error
        request = next((absence for absence in absences if absence.request == proposal.request), None)
        if request is None:
            raise ToolError(f"{proposal.person} has no request {proposal.request!r}. Look for it with list_absences.")
        return request

    def _check_habit(self, proposal: Proposal) -> None:
        """They really work less than scheduled, and often."""
        if proposal.day is not None:
            raise ToolError("talk_about_hours is not about one day: the day must be null.")
        days = self._data.person_days(person=proposal.person, period=self._data.history)
        by_month = Counter(day.day.month for day in days if day.is_short)
        short_days = by_month.total()
        if short_days < SHORT_DAYS_FOR_A_TALK:
            raise ToolError(
                f"{proposal.person} has {short_days} days worked for less than scheduled, which is not a habit. If "
                "the balance is negative because of an open or missing day, that day is the problem."
            )
        # The tool returns the count, and it still wrote 14 for somebody with 13.
        text = f"{proposal.reason} {proposal.message or ''}"
        named = [month for month in range(1, 13) if re.search(_month(month), text, re.IGNORECASE)]
        right = {short_days, *(by_month[month] for month in named or by_month)}
        if {int(number) for number in _DAYS.findall(text)} - right:
            # Written as "October 12", it was taken for a date.
            counts = ", ".join(f"{number} days in {MONTHS['en'][month - 1]}" for month, number in by_month.items())
            raise ToolError(
                f"You wrote a wrong number of days. {proposal.person} worked less than scheduled on {counts}. Record "
                "it again with the right number, or without any."
            )

    def _check_day(self, proposal: Proposal) -> None:
        """The day is what the action says it is."""
        history = self._data.history
        if proposal.day is None or proposal.day not in history:
            raise ToolError(
                f"{proposal.action} needs a day between {history.first_day.isoformat()} and "
                f"{history.last_day.isoformat()}."
            )
        days = self._data.person_days(person=proposal.person, period=Period(proposal.day, proposal.day))
        if not days:
            raise ToolError(f"{proposal.person} did not have to work on {proposal.day.isoformat()}.")
        wanted, meaning = _WANTED[proposal.action]
        if not wanted(days[0]):
            raise ToolError(f"{proposal.day.isoformat()} is not {meaning} for {proposal.person}.")
        self._check_message(proposal, days[0])

    def _check_workplaces(self, proposal: Proposal) -> None:
        """The texts only name workplaces where the person works. The model once moved somebody to another one."""
        text = f"{proposal.reason} {proposal.message or ''}"
        named = {name for name in self._data.workplaces if re.search(rf"\b{re.escape(name)}\b", text)}
        if not named:
            return
        days = self._data.person_days(person=proposal.person, period=self._data.history)
        theirs = {day.workplace for day in days}
        if theirs and named - theirs:
            raise ToolError(f"{proposal.person} works at {', '.join(sorted(theirs))}, not at what you wrote.")

    def _check_message(self, proposal: Proposal, day: PersonDayDetail) -> None:
        """Only the times on record for that day can be mentioned. Any other, even the scheduled one, is a hint."""
        message = proposal.message or ""
        recorded = {f"{moment:%H:%M}" for moment in (day.clocked_in, day.clocked_out) if moment}
        # A long day has both times, and its length can be mentioned: "14 h" is not a time there.
        hints_otherwise = proposal.action is not Action.ASK_LONG_DAY and _OTHER_TIMES.search(message)
        if _times(message) - recorded or hints_otherwise:
            raise ToolError("Do not suggest a time in the message. Only the clocked ones can be mentioned.")


_WANTED: dict[Action, tuple[Callable[[PersonDayDetail], bool], str]] = {
    Action.ASK_CLOCK_OUT: (lambda day: day.state is DayState.OPEN, "an open day"),
    Action.ASK_MISSING_DAY: (lambda day: day.state is DayState.NO_CLOCK_IN, "a day without a clock-in"),
    Action.ASK_LONG_DAY: (lambda day: day.is_long, "an unusually long day"),
    Action.REVIEW_NOTE: (
        lambda day: bool(day.notes) and (day.is_long or day.state is not DayState.CLOSED),
        "a day with both a problem and a note",
    ),
}


def _month(month: int) -> str:
    """Match the name of a month."""
    return rf"\b(?:{MONTHS['es'][month - 1]}|{MONTHS['en'][month - 1]})\b"


def _times(text: str) -> set[str]:
    """Find the times of day in a text, written the same way."""
    return {time.zfill(5) for time in _TIME.findall(text)}


def _day(text: str | None) -> date | None:
    """Read the day of a proposal."""
    if text is None:
        return None
    try:
        return date.fromisoformat(text)
    except ValueError as error:
        raise ToolError(f"Invalid day {text!r}. Write it as YYYY-MM-DD.") from error
