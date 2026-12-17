"""Judges the close of a whole month: the proposals, compared with the ones the data calls for."""

import re
from calendar import monthrange
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from statistics import median
from typing import Any

from copilot.agent import Agent, Answer
from copilot.periods import MONTHS, Period
from copilot.proposals import ABSENCE_ACTIONS, SHORT_DAYS_FOR_A_TALK, Action, Proposal
from copilot.review import language
from copilot.team_data import AbsenceStatus
from evaluation.budget import Budget
from evaluation.checks import durations_in
from evaluation.fixed_rules import close_with_fixed_rules, close_with_key_words
from fictional_company.answers import Answers, Cause
from fictional_company.models import Company
from fictional_company.team_data import FictionalTeamData

LABELS = {
    "right_proposals": "Right proposals",
    "right_with_fixed_rules": "The same, from a program with fixed rules",
    "right_with_key_words": "The same, from a program that looks for key words",
    "right_about_notes": "Right proposals about days with a note",
    "key_words_about_notes": "The same, from a program that looks for key words",
    "well_written": "Reasons without a wrong language, workplace or count",
    "perfect_months": "Months with every proposal right and well written",
    "not_needed_per_month": "Proposals that were not needed, per month",
    "supported_months": "Months without an invented time or duration",
    "cost_per_month_usd": "Average cost per month",
    "median_seconds": "Time per month, median",
}

_SHORT_DAYS = re.compile(r"\b(\d+) (?:\w+ )?(?:días|jornadas)\b(?! (?:abiert|sin\b|de (?:vacaciones|baja)))", re.I)
_CLOCK_TIME = re.compile(r"\b\d{1,2}:\d{2}\b")


@dataclass(frozen=True, slots=True)
class Problem:
    """Something to settle: a person's day, their request, or neither when it is about their hours in general."""

    person: str
    day: date | None = None
    request: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class CorrectClose:
    """What has to be proposed about a month, and what may be. `causes` says what was behind each problem."""

    required: dict[Problem, frozenset[Action]]
    optional: frozenset[Problem]
    causes: dict[Problem, str]

    @property
    def with_note(self) -> list[Problem]:
        """The problems of days on which the employee wrote something."""
        return [problem for problem, cause in self.causes.items() if cause.startswith("note_")]


@dataclass(frozen=True, slots=True, kw_only=True)
class CloseResult:
    """One month closed once."""

    seed: int
    month: str
    outcome: str
    required: int
    right: int
    right_with_fixed_rules: int
    right_with_key_words: int
    with_note: int
    right_about_notes: int
    key_words_about_notes: int
    wrong_action: list[str]
    missed: list[str]
    not_needed: list[str]
    badly_written: list[str]
    unsupported: list[str]
    rejected_by_code: list[str]
    answer: str
    proposals: list[dict[str, Any]]
    cost_usd: float
    seconds: float


def correct_close(company: Company, answers: Answers, period: Period) -> CorrectClose:
    """Work out the proposals from what the generator decided.

    Args:
        company (Company): The company, for the requests behind the missing days.
        answers (Answers): Its correct answers.
        period (Period): The month.

    Returns:
        CorrectClose: One problem for each anomaly, with the actions that settle it.
    """
    asks = (
        (answers.open_days, Action.ASK_CLOCK_OUT),
        (answers.missing_days, Action.ASK_MISSING_DAY),
        (answers.long_days, Action.ASK_LONG_DAY),
    )
    required: dict[Problem, frozenset[Action]] = {}
    causes: dict[Problem, str] = {}
    for anomalies, ask in asks:
        for anomaly in anomalies:
            if anomaly.day not in period:
                continue
            problem, actions = Problem(anomaly.person_id, day=anomaly.day), {ask}
            if anomaly.cause is Cause.NOTE_EXPLAINS:
                actions = {Action.REVIEW_NOTE}
            elif anomaly.cause is Cause.PENDING_REQUEST:
                problem = Problem(anomaly.person_id, request=_request_for(company, anomaly.person_id, anomaly.day))
                actions = set(ABSENCE_ACTIONS)
            required[problem] = frozenset(actions)
            causes[problem] = anomaly.cause

    short_days = Counter(entry.person_id for entry in answers.short_days if entry.day in period)
    optional = set()
    for person_id, times in short_days.items():
        problem = Problem(person_id)
        if times >= SHORT_DAYS_FOR_A_TALK:
            required[problem] = frozenset({Action.TALK_ABOUT_HOURS})
            causes[problem] = "short_days"
        else:
            optional.add(problem)
    return CorrectClose(required=required, optional=frozenset(optional), causes=causes)


def _request_for(company: Company, person_id: str, day: date) -> str:
    """Find the pending request behind a missing day."""
    return next(
        absence.id
        for absence in company.absences
        if absence.person_id == person_id
        and absence.status is AbsenceStatus.PENDING
        and absence.first_day <= day <= absence.last_day
    )


def judge_close(correct: CorrectClose, proposals: Iterable[Proposal]) -> dict[str, Any]:
    """Compare proposals with the correct ones. Each list says what went wrong, to read it later."""
    made = {Problem(p.person, p.day, p.request): p for p in proposals}
    right = [problem for problem, p in made.items() if p.action in correct.required.get(problem, ())]
    return {
        "required": len(correct.required),
        "right": len(right),
        "wrong_action": [
            f"{_written(problem)}: {made[problem].action} ({correct.causes[problem]})"
            for problem in made
            if problem in correct.required and problem not in right
        ],
        "missed": [
            f"{_written(problem)} ({cause})" for problem, cause in correct.causes.items() if problem not in made
        ],
        "not_needed": [
            f"{_written(problem)}: {p.action}"
            for problem, p in made.items()
            if problem not in correct.required and problem not in correct.optional
        ],
    }


def right_about_notes(correct: CorrectClose, proposals: Iterable[Proposal]) -> int:
    """Count the right proposals about days with a note. Those without one need no reading, and hide the difference."""
    made = {Problem(p.person, p.day, p.request): p.action for p in proposals}
    return sum(made.get(problem) in correct.required[problem] for problem in correct.with_note)


def badly_written(company: Company, answers: Answers, period: Period, proposals: Iterable[Proposal]) -> list[str]:
    """Find reasons with a mistake that the action does not show.

    Args:
        company (Company): The company, for where everybody works.
        answers (Answers): Its correct answers, for how many short days each person has.
        period (Period): The month.
        proposals (Iterable[Proposal]): What the agent proposed.

    Returns:
        list[str]: Reasons that are not in Spanish, the language of the question, that name somebody else's workplace or
            that get the number of short days wrong.
    """
    short_days = Counter(entry.person_id for entry in answers.short_days if entry.day in period)
    workplaces = {workplace.id: workplace.name for workplace in company.workplaces}
    theirs = {
        person.id: {workplaces[day.workplace_id] for schedule in person.schedules for day in schedule.days}
        for person in company.people
    }
    problems = []
    for proposal in proposals:
        found = []
        if language(proposal.reason) == "English":
            found.append("in English")
        elsewhere = {*workplaces.values()} - theirs[proposal.person]
        if any(re.search(rf"\b{re.escape(name)}\b", proposal.reason) for name in elsewhere):
            found.append("another workplace")
        counts = {int(count) for count in _SHORT_DAYS.findall(proposal.reason)}
        if proposal.action is Action.TALK_ABOUT_HOURS and counts - {short_days[proposal.person]}:
            found.append(f"{short_days[proposal.person]} short days")
        if found:
            problems.append(f"{', '.join(found)}: {proposal.reason}")
    return problems


def unsupported_figures(answer: Answer) -> list[str]:
    """Find exact durations and times of day that no tool returned, in the proposals or in the summary."""
    read = " ".join(call.result for call in answer.tool_calls if not call.failed)
    texts = [answer.text, *(f"{p.reason} {p.message or ''}" for p in answer.proposals)]
    return [f"{figure} in: {text}" for text in texts for figure in sorted(_figures(text) - _figures(read))]


def _figures(text: str) -> set[str]:
    """Find durations with their minutes, and times of day, written the same way. Round ones may be approximate."""
    durations = {f"{minutes // 60} h {minutes % 60:02} min" for minutes in durations_in(text) if minutes % 60}
    return durations | {time.zfill(5) for time in _CLOCK_TIME.findall(text)}


def close_months(
    agents: Mapping[int, Agent],
    companies: Mapping[int, tuple[Company, Answers]],
    months: Sequence[date],
    *,
    repeat: int,
    max_cost: Decimal,
    workers: int,
) -> list[CloseResult]:
    """Close every month of every company, several at a time, until they end or the money does.

    Args:
        agents (Mapping[int, Agent]): The agent of each company, by its seed.
        companies (Mapping[int, tuple[Company, Answers]]): The companies with their correct answers.
        months (Sequence[date]): The first day of each month to close.
        repeat (int): How many times to close each one.
        max_cost (Decimal): The US dollars after which no new month starts.
        workers (int): How many to close at a time.

    Returns:
        list[CloseResult]: The months closed. Fewer than expected if the money ran out.
    """
    budget = Budget(max_cost)

    def close_one(job: tuple[int, date]) -> CloseResult | None:
        seed, month = job
        if budget.is_spent:
            return None
        company, answers = companies[seed]
        answer = agents[seed].ask(f"Prepara el cierre de {MONTHS['es'][month.month - 1]} de {month.year}.")
        budget.spend(answer.cost_usd)
        period = _whole(month)
        correct = correct_close(company, answers, period)
        without_model = close_with_fixed_rules(FictionalTeamData(company), period)
        with_key_words = close_with_key_words(FictionalTeamData(company), period)
        return CloseResult(
            seed=seed,
            month=f"{month:%Y-%m}",
            outcome=answer.outcome,
            **judge_close(correct, answer.proposals),
            right_with_fixed_rules=judge_close(correct, without_model)["right"],
            right_with_key_words=judge_close(correct, with_key_words)["right"],
            with_note=len(correct.with_note),
            right_about_notes=right_about_notes(correct, answer.proposals),
            key_words_about_notes=right_about_notes(correct, with_key_words),
            badly_written=badly_written(company, answers, period, answer.proposals),
            unsupported=unsupported_figures(answer),
            rejected_by_code=[call.result for call in answer.tool_calls if call.failed],
            answer=answer.text,
            proposals=[
                {"action": p.action, "person": p.person, "day": p.day and p.day.isoformat(), "request": p.request}
                | {"reason": p.reason, "message": p.message}
                for p in answer.proposals
            ],
            cost_usd=float(answer.cost_usd),
            seconds=round(answer.seconds, 2),
        )

    jobs = [(seed, month) for _ in range(repeat) for seed in companies for month in months]
    with ThreadPoolExecutor(workers) as executor:
        return [result for result in executor.map(close_one, jobs) if result is not None]


def close_without_model(
    companies: Iterable[tuple[Company, Answers]], month: date
) -> dict[str, tuple[int, int, int, int]]:
    """Close a month of several companies with the two programs that do not use a model.

    Args:
        companies (Iterable[tuple[Company, Answers]]): The companies with their correct answers.
        month (date): Its first day.

    Returns:
        dict[str, tuple[int, int, int, int]]: For each program, how many proposals are right and how many there had to
            be, in all and about days with a note.
    """
    period = _whole(month)
    totals = {"Fixed rules": Counter[str](), "Key words": Counter[str]()}
    for company, answers in companies:
        data, correct = FictionalTeamData(company), correct_close(company, answers, period)
        for total, close in zip(totals.values(), (close_with_fixed_rules, close_with_key_words), strict=True):
            proposals = close(data, period)
            total["right"] += judge_close(correct, proposals)["right"]
            total["required"] += len(correct.required)
            total["right_about_notes"] += right_about_notes(correct, proposals)
            total["with_note"] += len(correct.with_note)
    return {
        name: (total["right"], total["required"], total["right_about_notes"], total["with_note"])
        for name, total in totals.items()
    }


def _whole(month: date) -> Period:
    """Take a month from its first day to its last."""
    return Period(month, month.replace(day=monthrange(month.year, month.month)[1]))


def summarize_closes(results: Sequence[CloseResult]) -> dict[str, float | None]:
    """Work out every metric over all the problems of all the months."""
    if not results:
        return dict.fromkeys(LABELS)
    months, required = len(results), sum(result.required for result in results)
    with_note = sum(result.with_note for result in results)
    proposals = sum(len(result.proposals) for result in results)
    perfect = sum(
        result.right == result.required and not result.not_needed and not result.badly_written for result in results
    )
    return {
        "right_proposals": sum(result.right for result in results) / required,
        "right_with_fixed_rules": sum(result.right_with_fixed_rules for result in results) / required,
        "right_with_key_words": sum(result.right_with_key_words for result in results) / required,
        "right_about_notes": sum(result.right_about_notes for result in results) / with_note if with_note else None,
        "key_words_about_notes": (
            sum(result.key_words_about_notes for result in results) / with_note if with_note else None
        ),
        "well_written": 1 - sum(len(result.badly_written) for result in results) / proposals if proposals else None,
        "perfect_months": perfect / months,
        "not_needed_per_month": sum(len(result.not_needed) for result in results) / months,
        "supported_months": sum(not result.unsupported for result in results) / months,
        "cost_per_month_usd": sum(result.cost_usd for result in results) / months,
        "median_seconds": median(result.seconds for result in results),
    }


def summarize_by_month(results: Sequence[CloseResult]) -> dict[str, dict[str, float | None]]:
    """Work out the metrics of each month on its own: not all of them have the same to think about."""
    return {
        month: summarize_closes([result for result in results if result.month == month])
        for month in sorted({result.month for result in results})
    }


def _written(problem: Problem) -> str:
    """Write a problem in a line."""
    return " ".join(str(part) for part in (problem.person, problem.day, problem.request) if part)
