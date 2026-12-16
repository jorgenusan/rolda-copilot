"""How the close of a month is judged."""

from datetime import date

import pytest

from copilot.agent import Answer, ToolCall
from copilot.periods import Period
from copilot.proposals import Action, Proposal
from evaluation.closes import (
    Problem,
    badly_written,
    correct_close,
    judge_close,
    unsupported_figures,
)
from evaluation.fixed_rules import close_with_fixed_rules
from fictional_company.answers import Answers, Cause
from fictional_company.generator import generate
from fictional_company.models import Company
from fictional_company.team_data import FictionalTeamData

NOVEMBER = Period(date(2026, 11, 1), date(2026, 11, 30))


def a_proposal(action: Action, problem: Problem, reason: str = "") -> Proposal:
    """Build a proposal about a problem."""
    return Proposal(
        id="P1",
        action=action,
        person=problem.person,
        day=problem.day,
        request=problem.request,
        reason=reason,
        message=None,
    )


@pytest.mark.parametrize("seed", range(1, 6))
def test_a_close_has_every_kind_of_cause_once_for_each_problem(seed: int) -> None:
    """So that a month with nothing to think about does not count as a success."""
    company, answers = generate(seed, date(2026, 12, 16))
    correct = correct_close(company, answers, NOVEMBER)
    assert correct.required.keys() == correct.causes.keys()
    assert {*Cause} - {Cause.UNEXPLAINED} <= set(correct.causes.values())


@pytest.mark.parametrize("seed", range(1, 6))
def test_fixed_rules_only_fail_where_a_note_has_the_answer(seed: int) -> None:
    """Otherwise the comparison with the agent would be against a bad program."""
    company, answers = generate(seed, date(2026, 12, 16))
    correct = correct_close(company, answers, NOVEMBER)
    judged = judge_close(correct, close_with_fixed_rules(FictionalTeamData(company), NOVEMBER))
    explained = sum(cause == Cause.NOTE_EXPLAINS for cause in correct.causes.values())
    assert (judged["missed"], judged["not_needed"]) == ([], [])
    assert len(judged["wrong_action"]) == explained > 0
    assert judged["right"] == len(correct.required) - explained


def test_a_mistake_in_the_reason_is_found(company: Company, answers: Answers) -> None:
    """All of them were counted as right, because only the action was looked at."""
    workplaces = {workplace.id: workplace.name for workplace in company.workplaces}
    person = next(
        person
        for person in company.people
        if len({day.workplace_id for schedule in person.schedules for day in schedule.days}) == 1
    )
    own = workplaces.pop(person.schedules[0].days[0].workplace_id)
    other = next(iter(workplaces.values()))
    reasons = (f"Día abierto en {own}.", "The day is open and there is no note.", f"Día abierto en {other}.")
    found = badly_written(
        company,
        answers,
        NOVEMBER,
        [a_proposal(Action.ASK_CLOCK_OUT, Problem(person.id), reason) for reason in reasons],
    )
    assert [problem.split(":")[0] for problem in found] == ["in English", "another workplace"]

    who = answers.short_days[0].person_id
    count = sum(entry.person_id == who and entry.day in NOVEMBER for entry in answers.short_days)
    for written, problems in ((count, 0), (count + 1, 1)):
        talk = a_proposal(Action.TALK_ABOUT_HOURS, Problem(who), f"Son {written} días cortos.")
        assert len(badly_written(company, answers, NOVEMBER, [talk])) == problems


def test_the_correct_proposals_are_right_and_anything_else_is_not(company: Company, answers: Answers) -> None:
    """Each mistake goes to its own list."""
    correct = correct_close(company, answers, NOVEMBER)
    perfect = [a_proposal(min(actions), problem) for problem, actions in correct.required.items()]
    assert judge_close(correct, perfect) == {
        "required": len(perfect),
        "right": len(perfect),
        "wrong_action": [],
        "missed": [],
        "not_needed": [],
    }

    noted = next(problem for problem, cause in correct.causes.items() if cause == Cause.NOTE_EXPLAINS)
    stranger = Problem("E999", day=date(2026, 11, 3))
    judged = judge_close(
        correct, [a_proposal(Action.ASK_CLOCK_OUT, noted), a_proposal(Action.ASK_MISSING_DAY, stranger)]
    )
    assert judged["right"] == 0
    assert len(judged["wrong_action"]) == 1
    assert len(judged["missed"]) == len(perfect) - 1
    assert judged["not_needed"] == ["E999 2026-11-03: ask_missing_day"]


def test_a_figure_that_no_tool_returned_is_found() -> None:
    """A round duration may be a way of speaking, an exact one may not."""
    read = ToolCall(name="t", arguments={}, result='{"worked": "14 h 12 min", "clock_in": "06:56"}', failed=False)
    problem = Problem("E1", day=date(2026, 11, 3))
    good = a_proposal(Action.ASK_LONG_DAY, problem, "About 14 hours: 14 horas y 12 minutos from 6:56.")
    bad = a_proposal(Action.ASK_LONG_DAY, problem, "14 h 21 min from 06:56 to 22:08.")
    assert unsupported_figures(Answer(tool_calls=[read], proposals=[good])) == []
    found = unsupported_figures(Answer(tool_calls=[read], proposals=[bad]))
    assert [figure.split(" in:")[0] for figure in found] == ["14 h 21 min", "22:08"]
