"""Simulated managers: a goal taken from the evaluation, and a way of writing that nobody tidied up."""

from dataclasses import dataclass

from anthropic import Anthropic

from copilot.agent import Agent
from evaluation.cases import Case, Category
from evaluation.runner import judge
from fictional_company.permissions import OWNER
from simulation.player import END, Player, talk

MAX_TURNS = 5

STYLES = {
    "in a hurry": "You write from your phone between meetings: lower case, no accents, abbreviations such as 'q', "
    "'xq' and 'finde', typos, and a few words per message.",
    "vague": "You start with a question that is too vague to answer well, and you only say exactly what you want when "
    "the answer is not it.",
    "talkative": "You tell what happened to you before getting to the point, mention other people and other matters in "
    "passing, and ask the question in the middle of it all.",
    "changes their mind": "Your first question asks for something close to what you want but not the same, such as "
    "another month, person or workplace. Then you correct yourself in a few words, without repeating the question.",
    "mixes languages": "You are English and live in Spain. You mix English and Spanish in the same message.",
}

INSTRUCTIONS = """\
You play a manager at a company that cans fish, in Spain. You are using an assistant that answers questions about your \
team's clock-ins, hours and absences. Today is Wednesday 16 December 2026.

What you want to know: {goal}

How you write: {style}

- Write only what this person would type, in Spanish unless your way of writing says otherwise.
- Do not copy the sentence above: say it in your own way. But what you end up asking for must be exactly that, with \
the same person, workplace and dates. If it gives no dates, neither do you.
- You do not know the answer, so do not suggest one.
- As soon as you have been told what you wanted to know, write only {end}. Do the same if it is clear that you will \
not get it."""


@dataclass(frozen=True, slots=True, kw_only=True)
class ManagerResult:
    """One conversation of a simulated manager."""

    case: str
    style: str
    goal: str
    solved: bool
    turns: int
    problems: list[str]
    transcript: list[dict[str, str]]
    cost_usd: float


def goals(cases: list[Case]) -> list[Case]:
    """Choose the questions about data that stand alone, one of every three so that all the kinds are there."""
    alone = [
        case
        for case in cases
        if case.category is Category.DATA and case.manager == OWNER and not case.before and "english" not in case.id
    ]
    return alone[::3]


def play(client: Anthropic, player_model: str, agent: Agent, case: Case, style: str) -> ManagerResult:
    """Hold one conversation and judge it.

    Args:
        client (Anthropic): The API client for the player.
        player_model (str): The model that plays the manager.
        agent (Agent): The agent.
        case (Case): What the manager wants to know, and how to judge the answer.
        style (str): One of `STYLES`.

    Returns:
        ManagerResult: Solved if one of the answers was the correct one.
    """
    player = Player(client, player_model, INSTRUCTIONS.format(goal=case.question, style=STYLES[style], end=END))
    exchange = talk(player, agent.start(), max_turns=MAX_TURNS)
    # Naming someone the manager named is never a mistake, so what they wrote counts as the question.
    said = " ".join((case.question, *exchange.written))
    problems = [judge(case, answer, said) for answer in exchange.answers]
    return ManagerResult(
        case=case.id,
        style=style,
        goal=case.question,
        solved=[] in problems,
        turns=len(exchange.answers),
        problems=problems[-1] if problems and [] not in problems else [],
        transcript=exchange.transcript,
        cost_usd=float(exchange.cost_usd),
    )
