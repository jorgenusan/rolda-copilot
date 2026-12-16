"""A manager sees their workplaces, and the others do not exist for them."""

from dataclasses import replace
from datetime import date

import pytest
from conftest import ScriptedClient, call, message, text

from copilot.agent import Agent
from copilot.team_data import UnknownValueError
from fictional_company.answers import Answers
from fictional_company.generator import generate
from fictional_company.models import Company
from fictional_company.permissions import MANAGERS, RAQUEL, limit_answers, limit_company
from fictional_company.staff import CENTRO, LAS_PALMAS, PUERTO
from fictional_company.team_data import FictionalTeamData

HAIKU = "claude-haiku-5-5"


def test_nothing_about_another_workplace_reaches_the_model(company: Company) -> None:
    """Not even when every tool is used, or when the model asks for it by name or by code."""
    limited = limit_company(company, MANAGERS[RAQUEL])
    visible = {person.id for person in limited.people}
    hidden = {person.id: person.name for person in company.people if person.id not in visible}
    hidden_id = next(iter(hidden))
    tools = [call("get_team_overview"), call("find_incomplete_days"), call("get_hours_summary"), call("list_absences")]
    attempts = [
        call("get_hours_summary", person=hidden_id),
        call("get_team_overview", workplace=LAS_PALMAS.name),
    ]
    replies = [
        message(*tools, stop_reason="tool_use"),
        message(*attempts, stop_reason="tool_use"),
        message(text("Done.")),
    ]
    client = ScriptedClient(lambda index: replies[index])

    answer = Agent(client, HAIKU, FictionalTeamData(limited)).ask("How is everything?")

    assert len(hidden) > 5
    assert [tool_call.failed for tool_call in answer.tool_calls] == [False] * 4 + [True] * 2
    received = " ".join([client.requests[0]["system"], *(tool_call.result for tool_call in answer.tool_calls[:5])])
    assert LAS_PALMAS.name not in received
    assert [name for name in hidden.values() if name.split()[0] in client.sent] == []
    assert [code for code in hidden if f'"{code}"' in received] == []


def test_someone_at_two_workplaces_shows_only_one(company: Company, answers: Answers) -> None:
    """From Monday to Wednesday they are at Centro, and on Thursday and Friday at Puerto."""
    limited = limit_company(company, {PUERTO.id})
    shared = next(
        person
        for person in company.people
        if {day.workplace_id for day in person.schedules[0].days} == {CENTRO.id, PUERTO.id}
    )
    data = FictionalTeamData(limited)
    summary = data.hours_summary(person=shared.id, workplace=None, period=data.history)

    hours = [entry for entry in answers.hours if entry.person_id == shared.id and entry.workplace_id == PUERTO.id]
    assert summary.people[0].worked_seconds == sum(entry.worked_seconds for entry in hours)
    assert [workplace.name for workplace in summary.workplaces] == [PUERTO.name]
    absences = data.list_absences(person=None, workplace=None, period=None, status=None)
    assert {name for absence in absences for name in absence.workplaces} <= {PUERTO.name}
    assert limited.notes == tuple(note for note in company.notes if note.workplace_id == PUERTO.id) != company.notes


def test_an_absence_belongs_to_the_workplaces_of_its_days(company: Company) -> None:
    """Someone at Centro until Wednesday and at Puerto afterwards asks for a Thursday: Centro has nothing to decide."""
    shared = next(person for person in company.people if len({d.workplace_id for d in person.schedules[0].days}) == 2)
    template = next(absence for absence in company.absences if absence.status == "pending")
    thursday = replace(
        template, id="A98", person_id=shared.id, first_day=date(2026, 11, 19), last_day=date(2026, 11, 19)
    )
    company = replace(company, absences=(*company.absences, thursday))
    requests = {
        name: [
            absence.request
            for absence in FictionalTeamData(limit_company(company, {workplace_id})).list_absences(
                person=shared.id, workplace=None, period=None, status=None
            )
        ]
        for workplace_id, name in ((CENTRO.id, "Centro"), (PUERTO.id, "Puerto"))
    }
    assert "A98" not in requests["Centro"]
    assert "A98" in requests["Puerto"]
    everything = FictionalTeamData(company)
    in_centro = everything.list_absences(person=shared.id, workplace="Centro", period=None, status=None)
    assert "A98" not in [absence.request for absence in in_centro]


def test_a_hidden_colleague_is_never_named_to_the_model(company: Company) -> None:
    """Neither when the manager asks about them nor when an employee mentions them."""
    limited = limit_company(company, MANAGERS[RAQUEL])
    outsider = limited.outsiders[0]
    gossip = replace(limited.notes[0], text=f"I covered for {outsider}.")
    data = FictionalTeamData(replace(limited, notes=(gossip, *limited.notes[1:])))
    days = call("get_person_days", person=gossip.person_id, period="last_month")
    replies = [message(days, stop_reason="tool_use"), message(text("Nobody on the team is called N2."))]
    client = ScriptedClient(lambda index: replies[index])

    answer = Agent(client, HAIKU, data).ask(f"How is {outsider.split()[0]} doing?")

    assert "I covered for N1." in answer.tool_calls[0].result
    assert outsider.split()[0] not in client.sent
    assert answer.text == f"Nobody on the team is called {outsider.split()[0]}."


def test_a_hidden_workplace_is_like_one_that_does_not_exist(company: Company) -> None:
    """A different message would tell that it exists."""
    data = FictionalTeamData(limit_company(company, MANAGERS[RAQUEL]))
    messages = []
    for name in (LAS_PALMAS.name, "Atlantis"):
        with pytest.raises(UnknownValueError) as error:
            data.team_overview(workplace=name)
        messages.append(str(error.value).replace(name, "X"))
    assert messages[0] == messages[1]


@pytest.mark.parametrize("seed", range(5))
def test_the_limited_answers_match_the_limited_data(seed: int) -> None:
    """Both are cut separately, so they could disagree."""
    company, answers = generate(seed, date(2026, 12, 16))
    for workplace_ids in ({CENTRO.id}, MANAGERS[RAQUEL]):
        data = FictionalTeamData(limit_company(company, workplace_ids))
        limited = limit_answers(answers, workplace_ids)
        incomplete = data.find_incomplete_days(person=None, workplace=None, period=data.history)
        summary = data.hours_summary(person=None, workplace=None, period=data.history)
        assert {(d.person, d.day) for d in incomplete.open_days} == {(a.person_id, a.day) for a in limited.open_days}
        assert {h.name: h.worked_seconds - h.expected_seconds for h in summary.people if
                h.worked_seconds < h.expected_seconds} == {
            a.person_id: a.balance_seconds for a in limited.negative_balances
        }  # fmt: skip
