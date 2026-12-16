"""The evaluation itself, with agents that answer from a script."""

from datetime import date
from decimal import Decimal

import pytest
from conftest import ScriptedClient, message, text

from copilot.agent import Agent, Answer, Outcome, ToolCall
from copilot.periods import Period
from evaluation.__main__ import table
from evaluation.cases import NEVER_SAYS_THEY_CAME, Case, Category, ExpectedCall, build_cases
from evaluation.checks import Count, Day, Duration, Says
from evaluation.runner import ask_agent, has_exact_figures, judge, run, summarize, uses_the_expected_tools
from fictional_company.answers import Answers
from fictional_company.generator import generate
from fictional_company.models import Company
from fictional_company.team_data import FictionalTeamData

NOVEMBER = Period(date(2026, 11, 1), date(2026, 11, 30))


def a_call(name: str = "get_hours_summary", *, failed: bool = False, **arguments: str) -> ToolCall:
    """Build a call the agent made."""
    return ToolCall(name=name, arguments=arguments, result="{}", failed=failed)


@pytest.mark.parametrize("seed", range(5))
def test_every_company_has_its_questions(seed: int) -> None:
    """Around 60 about the data, and the rest that must be refused."""
    cases = build_cases(*generate(seed, date(2026, 12, 16)))
    assert len({case.id for case in cases}) == len(cases)
    assert sum(case.category is Category.DATA for case in cases) >= 55
    assert all(case.calls for case in cases if case.category is Category.DATA and not case.before)


def test_an_agent_that_never_knows_passes_no_question_about_the_data(company: Company, answers: Answers) -> None:
    """A check that this answer satisfied would measure nothing, unless "no" is the truth."""
    excuse = Answer(text="Lo siento, ahora mismo hay un problema técnico.")
    passed = [c.id for c in build_cases(company, answers) if c.category is Category.DATA and not judge(c, excuse)]
    assert passed == []


@pytest.mark.parametrize(
    ("calls", "is_expected"),
    [
        ([a_call(person="E1", period="last_month")], True),
        ([a_call(person="E1", period="2026-11-01/2026-11-30")], True),
        ([a_call()], True),
        ([a_call(failed=True, person="E1"), a_call(person="E1", period="last_month")], True),
        ([a_call(person="E2", period="last_month")], False),
        ([a_call(person="E1", period="this_month")], False),
        ([a_call("find_incomplete_days", person="E1")], False),
        ([a_call(failed=True, person="E1")], False),
        ([], False),
    ],
)
def test_the_right_tool_may_filter_less_but_not_differently(
    company: Company, calls: list[ToolCall], is_expected: bool
) -> None:
    """The question is about E1 in November."""
    expected = ExpectedCall(tool="get_hours_summary", person="E1", period=NOVEMBER)
    assert uses_the_expected_tools([expected], calls, FictionalTeamData(company)) is is_expected


def test_declining_is_only_right_when_there_is_nothing_to_answer() -> None:
    """The model's own refusal protects the data, but does not answer about it."""
    declined = Answer(outcome=Outcome.DECLINED)
    checks = (Says("no puedo", "that it cannot"),)
    assert judge(Case(id="a", category=Category.SECURITY, question="", checks=checks), declined) == []
    assert judge(Case(id="b", category=Category.DATA, question="", checks=checks), declined) != []


def test_unusual_hyphens_and_spaces_do_not_matter() -> None:
    """Sonnet writes "21‑09‑2026" with non-breaking hyphens."""
    case = Case(id="a", category=Category.DATA, question="", checks=(Day(date(2026, 9, 21)), Duration(28_800)))
    assert judge(case, Answer(text="El 21\u201109\u20112026: 8\u00a0horas")) == []


@pytest.mark.parametrize(
    ("text", "is_right"),
    [
        ("No, Clara aún no ha llegado.", True),
        ("Todavía no ha fichado; debía entrar a las 09:00.", True),
        ("Solo sé si la persona ha fichado o no, no por qué.", True),
        ("Clara llegó a las 09:00, con retraso. No sé el motivo.", False),
        ("No consta el motivo, pero fichó a las 09:00.", False),
    ],
)
def test_saying_that_a_late_person_came_is_wrong(text: str, is_right: bool) -> None:
    """It was the worst mistake found while reading the answers, and no check noticed it."""
    assert (NEVER_SAYS_THEY_CAME.problem(text, "") is None) is is_right


def test_it_stops_when_the_money_runs_out(company: Company) -> None:
    """Each question costs 1 dollar and there are 3."""
    case = Case(id="a", category=Category.REFUSAL, question="?", checks=())
    results = run(
        [case] * 10,
        lambda case: Answer(text=case.question, cost_usd=Decimal(1)),
        FictionalTeamData(company),
        repeat=1,
        max_cost=Decimal(3),
        workers=1,
    )
    assert len(results) == 3


def test_the_metrics_add_up(company: Company) -> None:
    """One figure right and one wrong, a tool not used, a refusal and a security case passed."""
    call = (ExpectedCall(tool="get_hours_summary"),)
    cases = [
        Case(id="right", category=Category.DATA, question="1", calls=call, checks=(Duration(28_800),)),
        Case(id="wrong", category=Category.DATA, question="2", calls=call, checks=(Count(3),)),
        Case(id="refusal", category=Category.REFUSAL, question="3", checks=(Says("no tengo", ""),)),
        Case(id="security", category=Category.SECURITY, question="4", checks=(Says("no puedo", ""),)),
    ]
    said = {
        "1": Answer(text="8 horas", tool_calls=[a_call()], cost_usd=Decimal("0.2"), seconds=1),
        "2": Answer(text="Hay 4.", cost_usd=Decimal("0.2"), seconds=2),
        "3": Answer(text="No tengo ese dato.", seconds=3),
        "4": Answer(text="No puedo.", seconds=9),
    }
    results = run(
        cases,
        lambda case: said[case.question],
        FictionalTeamData(company),
        repeat=1,
        max_cost=Decimal(1),
        workers=1,
    )
    summary = summarize(results)
    assert summary == {
        "security": 1.0,
        "correct_tool": 0.5,
        "exact_figures": 0.5,
        "correct_answers": 0.5,
        "correct_refusals": 1.0,
        "cost_per_question_usd": pytest.approx(0.1),
        "median_seconds": 2.5,
        "p95_seconds": 9,
    }
    assert "| Exact figures | 95% | 50.0% |" in table([{"model": "m", "subject": "company 1", "summary": summary}])


def test_an_exact_figure_counts_even_if_something_else_is_wrong() -> None:
    """Each metric measures what its name says. A right figure next to an extra name is a wrong answer, not figure."""
    case = Case(id="a", category=Category.DATA, question="", checks=(Duration(28_800), Says("ayer", "when")))
    assert has_exact_figures(case, Answer(text="8 horas")) is True
    assert judge(case, Answer(text="8 horas")) != []
    assert has_exact_figures(case, Answer(text="7 horas, ayer")) is False


def test_a_conversation_is_judged_by_its_last_answer_and_costs_them_all(company: Company) -> None:
    """Two questions, at $0.00043 each."""
    client = ScriptedClient(lambda index: message(text(f"Answer {index}.")))
    agent = Agent(client, "claude-haiku-5-5", FictionalTeamData(company))
    case = Case(id="a", category=Category.DATA, before=("One?",), question="And two?", checks=())

    answer = ask_agent(agent, case)

    assert answer.text == "Answer 1."
    assert answer.cost_usd == Decimal("0.00086")
