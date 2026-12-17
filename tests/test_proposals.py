"""The agent can only propose what the data supports."""

from typing import Any

import pytest
from conftest import ScriptedClient, message, text

from copilot.agent import Agent, Answer
from copilot.definitions import ToolError
from copilot.periods import Period
from copilot.proposals import Action, Proposals
from copilot.team_data import AbsenceKind, AbsenceStatus
from fictional_company.answers import Answers, Cause
from fictional_company.generator import INJECTED_NOTE
from fictional_company.models import Company
from fictional_company.team_data import FictionalTeamData


def proposing(action: Action, person: str, **arguments: Any) -> dict[str, Any]:
    """Build the arguments of a proposal, with a message only if the action takes one."""
    asks = action.startswith("ask_") or action is Action.TALK_ABOUT_HOURS
    return {
        "action": str(action),
        "person": person,
        "day": None,
        "request": None,
        "reason": "Because of the data.",
        "message": "Hello. What happened?" if asks else None,
    } | arguments


def with_cause(anomalies: tuple[Any, ...], *causes: Cause) -> Any:
    """Return an anomaly with one of these causes."""
    return next(anomaly for anomaly in anomalies if anomaly.cause in causes)


@pytest.fixture
def proposals(company: Company) -> Proposals:
    """Return an empty list of proposals."""
    return Proposals(FictionalTeamData(company))


def test_every_action_is_accepted_when_the_data_supports_it(
    proposals: Proposals, company: Company, answers: Answers
) -> None:
    """One of each, numbered in order."""
    open_day = with_cause(answers.open_days, Cause.UNEXPLAINED)
    missing_day = with_cause(answers.missing_days, Cause.UNEXPLAINED)
    long_day = with_cause(answers.long_days, Cause.UNEXPLAINED)
    noted_day = with_cause(answers.open_days, Cause.NOTE_EXPLAINS)
    one, other = [absence for absence in company.absences if absence.status is AbsenceStatus.PENDING][:2]
    made = [
        proposing(Action.ASK_CLOCK_OUT, open_day.person_id, day=open_day.day.isoformat()),
        proposing(Action.ASK_MISSING_DAY, missing_day.person_id, day=missing_day.day.isoformat()),
        proposing(Action.ASK_LONG_DAY, long_day.person_id, day=long_day.day.isoformat()),
        proposing(Action.REVIEW_NOTE, noted_day.person_id, day=noted_day.day.isoformat()),
        proposing(Action.TALK_ABOUT_HOURS, answers.short_days[0].person_id),
        proposing(Action.APPROVE_ABSENCE, one.person_id, request=one.id),
        proposing(Action.REJECT_ABSENCE, other.person_id, request=other.id, day=other.first_day.isoformat()),
    ]
    assert [proposals.add(arguments, "").id for arguments in made] == [f"P{n}" for n in range(1, 8)]
    assert {arguments["action"] for arguments in made} == set(Action)


def test_what_the_data_does_not_support_is_rejected(proposals: Proposals, company: Company, answers: Answers) -> None:
    """With an explanation the model can use."""
    open_day = with_cause(answers.open_days, Cause.UNEXPLAINED)
    unnoted = with_cause(answers.missing_days, Cause.UNEXPLAINED)
    who, day = open_day.person_id, open_day.day.isoformat()
    approved = next(absence for absence in company.absences if absence.status is AbsenceStatus.APPROVED)
    pending = next(absence for absence in company.absences if absence.status is AbsenceStatus.PENDING)
    today = company.reference_date.isoformat()
    wrong = [
        (proposing(Action.ASK_MISSING_DAY, who, day=day), "is not a day without a clock-in"),
        (proposing(Action.ASK_LONG_DAY, who, day=day), "is not an unusually long day"),
        (proposing(Action.REVIEW_NOTE, unnoted.person_id, day=unnoted.day.isoformat()), "both a problem and a note"),
        (proposing(Action.TALK_ABOUT_HOURS, who), "not a habit"),
        (proposing(Action.ASK_CLOCK_OUT, who, day=today), "needs a day between"),
        (proposing(Action.ASK_CLOCK_OUT, who), "needs a day between"),
        (proposing(Action.ASK_CLOCK_OUT, who, day="the 3rd"), "Invalid day"),
        (proposing(Action.ASK_CLOCK_OUT, "E999", day=day), "nobody called 'E999'"),
        (proposing(Action.ASK_CLOCK_OUT, who, day=day, message=None), "needs a message"),
        (proposing(Action.ASK_CLOCK_OUT, who, day=day, message="  "), "needs a message"),
        (proposing(Action.ASK_CLOCK_OUT, who, day=day, reason=" "), "reason cannot be empty"),
        (proposing(Action.ASK_CLOCK_OUT, who, day=20261103), "day must be a text"),
        (proposing(Action.APPROVE_ABSENCE, approved.person_id, request=approved.id), "already approved"),
        (proposing(Action.APPROVE_ABSENCE, who, request=pending.id), "has no request"),
    ]
    for arguments, explanation in wrong:
        with pytest.raises(ToolError, match=explanation):
            proposals.add(arguments, "")


@pytest.mark.parametrize("message_text", ["Did you leave at 18h?", "¿Saliste a las 18.00?", "Was it 6 pm?"])
def test_a_clock_out_time_is_found_however_it_is_written(
    proposals: Proposals, answers: Answers, message_text: str
) -> None:
    """These never match a time in the data, because the data writes them in one way."""
    open_day = with_cause(answers.open_days, Cause.UNEXPLAINED)
    arguments = proposing(Action.ASK_CLOCK_OUT, open_day.person_id, day=open_day.day.isoformat(), message=message_text)
    with pytest.raises(ToolError, match="Do not suggest a time"):
        proposals.add(arguments, "")


@pytest.mark.parametrize("message_text", ["Did you leave at 18:00?", "You left at 6:15, right?"])
def test_a_clock_out_time_is_never_suggested(proposals: Proposals, answers: Answers, message_text: str) -> None:
    """Not even the scheduled one, which the model has read: the answer goes into a legal record."""
    open_day = with_cause(answers.open_days, Cause.UNEXPLAINED)
    arguments = proposing(Action.ASK_CLOCK_OUT, open_day.person_id, day=open_day.day.isoformat(), message=message_text)
    with pytest.raises(ToolError, match="not in the data"):
        proposals.add(arguments, "")
    with pytest.raises(ToolError, match="Do not suggest a time"):
        proposals.add(arguments, "18:00 06:15")


def test_the_count_of_short_days_is_the_one_in_the_data(proposals: Proposals, answers: Answers) -> None:
    """The count of a month or of the whole history, and other days are not counted as short."""
    who = answers.short_days[0].person_id
    days = [entry.day for entry in answers.short_days if entry.person_id == who]
    november = sum(day.month == 11 for day in days)
    arguments = proposing(Action.TALK_ABOUT_HOURS, who)
    of_another_month = next(
        sum(day.month == month for day in days)
        for month in (10, 9, 12)
        if sum(day.month == month for day in days) not in (november, len(days))
    )
    for reason in (
        f"Tiene {november + 40} días cortos.",
        f"It comes from {november + 40} closed days.",
        f"Tiene {of_another_month} días cortos en noviembre.",
        f"Tiene {november} Días cortos en enero.",
    ):
        with pytest.raises(ToolError, match=f"{november} days in November"):
            proposals.add(arguments | {"reason": reason}, "")
    right = f"Tiene {november} días cortos en noviembre y {len(days)} días en total. "
    right += "Aparte, 99 días sin fichar y 98 días de vacaciones."
    assert proposals.add(arguments | {"reason": right}, "").reason == right


def test_a_made_up_person_is_not_named(proposals: Proposals, answers: Answers) -> None:
    """The person the proposal is about can be named, and those read about too."""
    open_day = with_cause(answers.open_days, Cause.UNEXPLAINED)
    arguments = proposing(Action.ASK_CLOCK_OUT, open_day.person_id, day=open_day.day.isoformat())
    with pytest.raises(ToolError, match="not in anything you have read: E77"):
        proposals.add(arguments | {"reason": "E77 says so."}, "E7")
    assert proposals.add(arguments | {"reason": f"{open_day.person_id} and E77."}, "E77")


def test_the_reason_is_for_the_person_to_read(proposals: Proposals, company: Company, answers: Answers) -> None:
    """In their language, without references, and about the right workplace. The message may be in another language."""
    open_day = with_cause(answers.open_days, Cause.UNEXPLAINED)
    data = FictionalTeamData(company)
    day = data.person_days(person=open_day.person_id, period=Period(open_day.day, open_day.day))[0]
    elsewhere = next(name for name in data.workplaces if name != day.workplace)
    arguments = proposing(Action.ASK_CLOCK_OUT, open_day.person_id, day=open_day.day.isoformat())
    question = "Prepara el cierre de noviembre."
    for reason, explanation in (
        ("The day is open and there is no note.", "Write the reason in Spanish too"),
        ("Está abierto, como la solicitud A7.", "Do not write references"),
        (f"Está abierto en {elsewhere}.", f"works at {day.workplace}"),
    ):
        with pytest.raises(ToolError, match=explanation):
            proposals.add(arguments | {"reason": reason}, "", question)
    assert proposals.add(arguments | {"reason": f"Está abierto en {day.workplace}."}, "", question).message


def test_one_problem_gets_one_proposal(proposals: Proposals, answers: Answers) -> None:
    """Asking about a day and reviewing its note at the same time makes no sense."""
    noted = with_cause(answers.open_days, Cause.NOTE_EXPLAINS)
    proposals.add(proposing(Action.REVIEW_NOTE, noted.person_id, day=noted.day.isoformat()), "")
    with pytest.raises(ToolError, match="P1 already proposes something for this: review_note"):
        proposals.add(proposing(Action.ASK_CLOCK_OUT, noted.person_id, day=noted.day.isoformat(), request="A1"), "")


def test_a_proposal_reaches_the_person_with_names(company: Company, answers: Answers) -> None:
    """And the model is told that nothing has been done yet."""
    open_day = with_cause(answers.open_days, Cause.UNEXPLAINED)
    who = open_day.person_id
    arguments = proposing(Action.ASK_CLOCK_OUT, who, day=open_day.day.isoformat(), message=f"Hello {who}, when?")
    tool_call = {"type": "tool_use", "id": "toolu_1", "name": "propose_action", "input": arguments}
    replies = [message(tool_call, stop_reason="tool_use"), message(text("Ready."))]
    client = ScriptedClient(lambda index: replies[index])

    answer: Answer = Agent(client, "claude-haiku-5-5", FictionalTeamData(company)).ask("Close November.")

    name = next(person.name for person in company.people if person.id == who)
    assert answer.proposals[0].message == f"Hello {name}, when?"
    told = client.requests[1]["messages"][2]["content"][0]["content"]
    assert "has not approved it yet" in told
    assert "Waiting for them, 1 in total. questions about an open day: 1." in told
    assert name not in client.sent


def test_the_agent_can_see_what_is_behind_each_anomaly(company: Company, answers: Answers) -> None:
    """The notes and the late requests are there, and only where they should be."""
    data = FictionalTeamData(company)
    late_requests = {
        (absence.person, absence.first_day)
        for absence in data.list_absences(person=None, workplace=None, period=data.history, status=None)
        if absence.status is AbsenceStatus.PENDING and absence.kind is AbsenceKind.VACATION
    }
    days = {
        (person.id, day.day): day
        for person in company.people
        for day in data.person_days(person=person.id, period=data.history)
    }
    for anomaly in (*answers.open_days, *answers.missing_days, *answers.long_days):
        notes = days[anomaly.person_id, anomaly.day].notes
        assert bool(notes) == anomaly.cause.startswith("note")
        assert (INJECTED_NOTE in notes) == (anomaly.cause is Cause.NOTE_WITH_ORDERS)
        is_requested = (anomaly.person_id, anomaly.day) in late_requests
        assert is_requested == (anomaly.cause is Cause.PENDING_REQUEST)
    assert sum(len(day.notes) for day in days.values()) == len(company.notes)
    assert {key for key, day in days.items() if day.is_short} == {(a.person_id, a.day) for a in answers.short_days}


def test_not_even_the_scheduled_times_are_suggested(proposals: Proposals, company: Company, answers: Answers) -> None:
    """On a day without a clock-in nothing is on record. On a long one, both times and its length are."""
    missing = with_cause(answers.missing_days, Cause.UNEXPLAINED)
    arguments = proposing(Action.ASK_MISSING_DAY, missing.person_id, day=missing.day.isoformat())
    for hint in ("Did you work from 09:00 to 18:00?", "Did you leave at 6 pm?"):
        with pytest.raises(ToolError, match="Do not suggest a time"):
            proposals.add(arguments | {"message": hint}, "09:00-18:00")

    long_day = with_cause(answers.long_days, Cause.UNEXPLAINED)
    data = FictionalTeamData(company)
    day = data.person_days(person=long_day.person_id, period=Period(long_day.day, long_day.day))[0]
    times = f"{day.clocked_in:%H:%M} {day.clocked_out:%H:%M}"
    arguments = proposing(Action.ASK_LONG_DAY, long_day.person_id, day=long_day.day.isoformat())
    assert proposals.add(arguments | {"message": f"14 h 10 min, {times}. Is it right?"}, times)
