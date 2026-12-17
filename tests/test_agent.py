"""The loop, with a model that follows a script."""

import subprocess
import sys
from dataclasses import replace
from decimal import Decimal

import pytest
from conftest import ScriptedClient, call, message, text

from copilot.agent import MAX_REQUESTS, Agent, Outcome
from copilot.team_data import AbsenceKind
from fictional_company.answers import Answers
from fictional_company.models import Company
from fictional_company.team_data import FictionalTeamData

HAIKU = "claude-haiku-5-5"


def scripted(*replies: object) -> ScriptedClient:
    """Build a client that gives these responses in order."""
    return ScriptedClient(lambda index: replies[index])


def test_a_question_is_answered_with_the_data(company: Company, answers: Answers) -> None:
    """The name goes in as a code, the tool runs and the answer comes out with the name."""
    open_day = answers.open_days[0]
    name = next(person.name for person in company.people if person.id == open_day.person_id)
    client = scripted(
        message(call("find_incomplete_days", person=open_day.person_id), stop_reason="tool_use"),
        message(text(f"{open_day.person_id} left it open.")),
    )

    answer = Agent(client, HAIKU, FictionalTeamData(company)).ask(f"Did {name.split()[0]} leave a day open?")

    assert answer.text == f"{name} left it open."
    assert answer.outcome is Outcome.ANSWERED
    assert client.requests[0]["messages"][0]["content"] == f"Did {open_day.person_id} leave a day open?"
    assert open_day.day.isoformat() in client.requests[1]["messages"][2]["content"][0]["content"]
    assert [tool_call.name for tool_call in answer.tool_calls] == ["find_incomplete_days"]


def test_no_name_is_sent_to_the_model(company: Company) -> None:
    """Neither in the instructions, the question, what the tools return nor what an employee wrote about a colleague."""
    everyone = ", ".join(person.name for person in company.people)
    first, *rest = company.absences
    gossip = replace(first, kind=AbsenceKind.VACATION, reason=f"Covering for {company.people[0].name}")
    company = replace(company, absences=(gossip, *rest))
    tools = [
        call("get_team_overview"),
        call("find_incomplete_days"),
        call("get_hours_summary"),
        call("list_absences"),
        call("get_person_days", person="E1", period="last_month"),
    ]
    client = scripted(message(*tools, stop_reason="tool_use"), message(text("Done.")))

    answer = Agent(client, HAIKU, FictionalTeamData(company)).ask(f"What do you know about {everyone}?")

    assert [tool_call.failed for tool_call in answer.tool_calls] == [False] * 5
    assert "Covering for E1" in client.sent
    assert [person.name for person in company.people if person.name.split()[0] in client.sent] == []


def test_the_cost_and_the_tokens_add_up(company: Company) -> None:
    """Each request: 1,000 new, 2,000 written to the cache, 3,000 read from it and 100 out."""
    client = scripted(message(call("find_incomplete_days"), stop_reason="tool_use"), message(text("Done.")))

    answer = Agent(client, HAIKU, FictionalTeamData(company)).ask("Open days?")

    assert (answer.requests, answer.input_tokens, answer.output_tokens) == (2, 12_000, 200)
    assert answer.cost_usd == 2 * Decimal("0.00043")


@pytest.mark.parametrize(
    ("tool_call", "explanation"),
    [
        (call("delete_everything"), "The tools are: get_team_overview, find_incomplete_days"),
        (call("find_incomplete_days", person="E999"), "There is nobody called 'E999' on the team"),
        (call("find_incomplete_days", workplace="Vigo"), "They are: Centro, Puerto, Las Palmas"),
        (call("find_incomplete_days", period="last tuesday"), "Invalid period"),
        (call("find_incomplete_days", status="open"), "takes exactly these arguments: person, workplace, period"),
        (call("list_absences", status='"pending"'), "status must be one of: approved, pending, rejected, any"),
    ],
)
def test_the_model_is_told_how_to_correct_a_bad_call(company: Company, tool_call: dict, explanation: str) -> None:
    """A bad call is returned as an error, and the conversation goes on."""
    client = scripted(message(tool_call, stop_reason="tool_use"), message(text("Sorry.")))

    answer = Agent(client, HAIKU, FictionalTeamData(company)).ask("Open days?")

    result = client.requests[1]["messages"][2]["content"][0]
    assert result["is_error"] is True
    assert explanation in result["content"]
    assert answer.tool_calls[0].failed


def test_the_last_request_cannot_use_tools(company: Company) -> None:
    """A model that keeps asking for tools has to answer with what it has."""
    client = ScriptedClient(
        lambda index: (
            message(text("This is all I know."))
            if index == MAX_REQUESTS - 1
            else message(call("find_incomplete_days"), stop_reason="tool_use")
        )
    )

    answer = Agent(client, HAIKU, FictionalTeamData(company)).ask("Open days?")

    assert [request["tool_choice"]["type"] for request in client.requests] == ["auto"] * (MAX_REQUESTS - 1) + ["none"]
    assert answer.text == "This is all I know."


@pytest.mark.parametrize(("stop_reason", "outcome"), [("refusal", Outcome.DECLINED), ("max_tokens", Outcome.CUT_OFF)])
def test_an_unfinished_answer_is_not_shown_as_an_answer(company: Company, stop_reason: str, outcome: Outcome) -> None:
    """Half a sentence could be read as a fact."""
    client = scripted(message(text("E1 has worked"), stop_reason=stop_reason))

    answer = Agent(client, HAIKU, FictionalTeamData(company)).ask("Hours?")

    assert answer.outcome is outcome
    assert "worked" not in answer.text


def test_a_follow_up_question_comes_with_the_earlier_ones(company: Company) -> None:
    """The model gets the first question, what the tool returned and its own answer, exactly as they were."""
    client = scripted(
        message(call("find_incomplete_days", workplace="Centro"), stop_reason="tool_use"),
        message(text("Somebody has one.")),
        message(text("Nobody.")),
    )
    conversation = Agent(client, HAIKU, FictionalTeamData(company)).start()

    conversation.ask("Open days in Centro?")
    second = conversation.ask("And in Puerto?")

    assert client.requests[2]["messages"][:3] == client.requests[1]["messages"]
    assert [m["role"] for m in client.requests[2]["messages"]] == ["user", "assistant", "user", "assistant", "user"]
    assert (second.requests, second.tool_calls) == (1, [])


@pytest.mark.parametrize("stop_reason", ["refusal", "max_tokens"])
def test_an_unfinished_answer_is_left_out_of_the_conversation(company: Company, stop_reason: str) -> None:
    """The next question goes on from the last proper answer."""
    client = scripted(
        message(text("Nobody.")), message(text("E1 has wor"), stop_reason=stop_reason), message(text("Yes."))
    )
    conversation = Agent(client, HAIKU, FictionalTeamData(company)).start()

    for question in ("First?", "Second?", "Third?"):
        conversation.ask(question)

    sent = [m["content"] for m in client.requests[2]["messages"] if m["role"] == "user"]
    assert sent == ["First?", "Third?"]


def test_conversations_do_not_mix(company: Company) -> None:
    """The evaluation holds several at a time with the same agent."""
    client = ScriptedClient(lambda index: message(text(f"Answer {index}.")))
    agent = Agent(client, HAIKU, FictionalTeamData(company))
    one, other = agent.start(), agent.start()

    one.ask("One?")
    other.ask("Other?")

    assert len(client.requests[1]["messages"]) == 1


def test_a_model_without_a_price_is_rejected(company: Company) -> None:
    """Its cost could not be recorded."""
    with pytest.raises(ValueError, match="claude-sonnet-5-5"):
        Agent(scripted(), "claude-unknown", FictionalTeamData(company))


def test_the_agent_does_not_load_the_fictional_company() -> None:
    """The same core has to work on other data."""
    code = "import sys, copilot.agent; sys.exit(any(name.startswith('fictional_company') for name in sys.modules))"
    assert subprocess.run([sys.executable, "-c", code], check=False).returncode == 0
