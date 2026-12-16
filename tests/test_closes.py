"""How the close of a month is judged."""

from datetime import date

import pytest

from copilot.agent import Answer, ToolCall
from copilot.periods import Period
from copilot.proposals import Action, Proposal
from evaluation.closes import (
    Problem,
    correct_close,
    judge_close,
    right_with_fixed_rules,
    unsupported_figures,
)
from fictional_company.answers import Answers, Cause
from fictional_company.generator import generate
from fictional_company.models import Company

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
    assert 0 < right_with_fixed_rules(correct) < len(correct.required)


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
