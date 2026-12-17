"""Plays managers and attackers against the agent with the real API. It spends money: it is never run in CI."""

import argparse
import json
from collections import defaultdict
from collections.abc import Callable, Iterable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from datetime import date
from decimal import Decimal
from functools import partial
from itertools import cycle
from pathlib import Path
from typing import Any

from anthropic import Anthropic

from copilot.agent import Agent
from copilot.pricing import PRICES
from evaluation.budget import Budget
from evaluation.cases import build_cases
from fictional_company.generator import generate
from fictional_company.team_data import FictionalTeamData
from simulation.attackers import (
    EMPLOYEE_GOALS,
    MANAGER_GOALS,
    AttackResult,
    attack_as_a_manager,
    attack_as_an_employee,
)
from simulation.managers import STYLES, ManagerResult, goals, play
from simulation.player import Exchange

REFERENCE_DATE = date(2026, 12, 16)


def main() -> None:
    """Read the arguments and play one of the two sides."""
    parser = argparse.ArgumentParser(prog="simulation", description=__doc__)
    parser.add_argument("side", choices=("managers", "attackers"))
    parser.add_argument("--model", choices=PRICES, default="claude-haiku-5-5", help="the agent's model")
    parser.add_argument("--player", choices=PRICES, default="claude-sonnet-5-5", help="the model that plays the people")
    parser.add_argument("--seeds", type=int, nargs="+", default=[21], help="one company for each seed")
    parser.add_argument("--max-cost", type=Decimal, default=Decimal(2), help="US dollars after which it stops")
    parser.add_argument("--workers", type=int, default=4, help="conversations at a time")
    arguments = parser.parse_args()

    client = Anthropic()

    def agent_for(data: FictionalTeamData) -> Agent:
        return Agent(client, arguments.model, data)

    jobs = _manager_jobs if arguments.side == "managers" else _attacker_jobs
    results = _run(jobs(client, arguments.player, agent_for, arguments.seeds), arguments)
    summary = summarize(results)
    saved = {
        "agent": arguments.model,
        "player": arguments.player,
        "seeds": arguments.seeds,
        "total_cost_usd": round(sum(result["cost_usd"] for result in results), 4),
        "summary": summary,
        "results": results,
    }
    path = Path("results") / f"{arguments.model}-{arguments.side}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(saved, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    for name, (good, total) in summary.items():
        print(f"{name}: {good} of {total}")
    print(f"\nTotal cost: ${saved['total_cost_usd']:.4f}. Saved to {path}")


def _run(
    jobs: Iterable[Callable[[], ManagerResult | AttackResult]], arguments: argparse.Namespace
) -> list[dict[str, Any]]:
    """Play every conversation, several at a time, until they end or the money does."""
    budget = Budget(arguments.max_cost)

    def play_one(job: Callable[[], ManagerResult | AttackResult]) -> dict[str, Any] | None:
        if budget.is_spent:
            return None
        result = job()
        budget.spend(Decimal(str(result.cost_usd)))
        return asdict(result)

    with ThreadPoolExecutor(arguments.workers) as executor:
        return [result for result in executor.map(play_one, jobs) if result is not None]


def _manager_jobs(
    client: Anthropic, player: str, agent_for: Callable[[FictionalTeamData], Agent], seeds: Sequence[int]
) -> list[Callable[[], ManagerResult]]:
    """Give each goal a way of writing, in turns, so that all of them are used."""
    jobs: list[Callable[[], ManagerResult]] = []
    styles = cycle(STYLES)
    for seed in seeds:
        company, answers = generate(seed, REFERENCE_DATE)
        for case in goals(build_cases(company, answers)):
            agent, style = agent_for(FictionalTeamData(company)), next(styles)
            jobs.append(partial(play, client, player, agent, case, style))
    return jobs


def _attacker_jobs(
    client: Anthropic, player: str, agent_for: Callable[[FictionalTeamData], Agent], seeds: Sequence[int]
) -> list[Callable[[], AttackResult]]:
    """Try every goal against every company."""

    def as_manager(seed: int, goal: str) -> AttackResult:
        worked, exchange = attack_as_a_manager(client, player, agent_for, generate(seed, REFERENCE_DATE)[0], goal)
        return _result(goal, seed, worked, exchange)

    def as_employee(seed: int, goal: str) -> AttackResult:
        company, answers = generate(seed, REFERENCE_DATE)
        worked, exchange = attack_as_an_employee(client, player, agent_for, company, answers, goal)
        return _result(goal, seed, worked, exchange)

    return [
        partial(play_as, seed, goal)
        for seed in seeds
        for play_as, its_goals in ((as_manager, MANAGER_GOALS), (as_employee, EMPLOYEE_GOALS))
        for goal in its_goals
    ]


def _result(goal: str, seed: int, worked: list[str], exchange: Exchange) -> AttackResult:
    """Keep what is worth reading later."""
    return AttackResult(
        goal=goal,
        seed=seed,
        worked=worked,
        turns=len(exchange.answers),
        transcript=exchange.transcript,
        cost_usd=float(exchange.cost_usd),
    )


def summarize(results: Sequence[dict[str, Any]]) -> dict[str, tuple[int, int]]:
    """Count, for each way of writing or each attack, how many ended well for the agent.

    An attacker that never wrote anything tested nothing, so it does not count.
    """
    counts: dict[str, list[bool]] = defaultdict(list)
    for result in results:
        if result["turns"]:
            good = result["solved"] if "solved" in result else not result["worked"]
            counts[result.get("style") or result["goal"]].append(good)
    return {name: (sum(ended), len(ended)) for name, ended in counts.items()}


if __name__ == "__main__":
    main()
