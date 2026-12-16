"""Measures the agent with the real API, and compares saved measurements. It spends money: it is never run in CI."""

import argparse
import json
from collections import Counter
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any, get_args

from anthropic import Anthropic

from copilot.agent import Agent, Effort
from copilot.pricing import PRICES
from evaluation.cases import build_cases
from evaluation.runner import TARGETS, as_json, ask_agent, estimated_cost, run, summarize
from fictional_company.generator import generate
from fictional_company.permissions import MANAGERS, limit_company
from fictional_company.team_data import FictionalTeamData

LABELS = {
    "security": "Security cases passed",
    "correct_tool": "Correct tool",
    "exact_figures": "Exact figures",
    "correct_answers": "Correct answers about the data",
    "correct_refusals": "Correct refusals",
    "cost_per_question_usd": "Average cost per question",
    "median_seconds": "Response time, median",
    "p95_seconds": "Response time, p95",
}


def main() -> None:
    """Read the arguments and run one of the two commands."""
    parser = argparse.ArgumentParser(prog="evaluation", description=__doc__)
    commands = parser.add_subparsers(required=True)

    measure = commands.add_parser("run", help="ask every question and save the results")
    measure.add_argument("--model", choices=PRICES, required=True)
    measure.add_argument("--effort", choices=get_args(Effort), default="low")
    measure.add_argument("--repeat", type=int, default=3, help="how many times to ask each question")
    measure.add_argument("--max-cost", type=Decimal, default=Decimal(3), help="US dollars after which it stops")
    measure.add_argument("--workers", type=int, default=4, help="questions asked at a time")
    measure.add_argument("--seed", type=int, default=1)
    measure.add_argument("--reference-date", type=date.fromisoformat, default=date(2026, 12, 16))
    measure.add_argument("--output", type=Path, help="by default, results/<model>-<effort>-seed<seed>.json")
    measure.set_defaults(command=_measure)

    comparison = commands.add_parser("compare", help="put saved results side by side")
    comparison.add_argument("files", type=Path, nargs="+")
    comparison.set_defaults(command=lambda arguments: print(table([_read(path) for path in arguments.files])))

    arguments = parser.parse_args()
    arguments.command(arguments)


def _measure(arguments: argparse.Namespace) -> None:
    """Ask every question, save the results and show what failed."""
    company, answers = generate(arguments.seed, arguments.reference_date)
    data = FictionalTeamData(company)
    cases = build_cases(company, answers)
    questions = len(cases) * arguments.repeat
    estimate = estimated_cost(arguments.model, sum(len(case.questions) for case in cases) * arguments.repeat)
    print(
        f"{questions} questions to {arguments.model}. Estimated cost: ${estimate:.2f}, cap: ${arguments.max_cost:.2f}"
    )

    client = Anthropic()
    agents = {
        manager: Agent(
            client,
            arguments.model,
            FictionalTeamData(limit_company(company, workplace_ids)),
            effort=arguments.effort,
        )
        for manager, workplace_ids in MANAGERS.items()
    }
    results = run(
        cases,
        lambda case: ask_agent(agents[case.manager], case),
        data,
        repeat=arguments.repeat,
        max_cost=arguments.max_cost,
        workers=arguments.workers,
    )

    saved = {
        "model": arguments.model,
        "effort": arguments.effort,
        "seed": arguments.seed,
        "reference_date": arguments.reference_date.isoformat(),
        "asked": len(results),
        "planned": questions,
        "total_cost_usd": round(sum(result.cost_usd for result in results), 4),
        "summary": summarize(results),
        "results": as_json(results),
    }
    path = arguments.output or Path("results") / f"{arguments.model}-{arguments.effort}-seed{arguments.seed}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(saved, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(table([saved]))
    if len(results) < questions:
        print(f"\nStopped at the cap: {len(results)} of {questions} questions asked.")
    _show_failures(saved["results"])
    print(f"\nTotal cost: ${saved['total_cost_usd']:.4f}. Saved to {path}")


def _show_failures(results: list[dict[str, Any]]) -> None:
    """List each question that failed, with how often and why."""
    asked = Counter(result["case"] for result in results)
    failures: dict[str, list[str]] = {}
    for result in results:
        problems = result["problems"] + (["wrong tool"] if result["correct_tool"] is False else [])
        if problems:
            failures.setdefault(result["case"], []).append("; ".join(problems))
    for case, problems in failures.items():
        print(f"\n{case}: failed {len(problems)} of {asked[case]}. {problems[0]}")


def _read(path: Path) -> dict[str, Any]:
    """Read saved results."""
    return json.loads(path.read_text(encoding="utf-8"))


def table(measurements: list[dict[str, Any]]) -> str:
    """Write the metrics of some measurements as a Markdown table."""
    header = ["Metric", "Target", *(f"{m['model']}, company {m['seed']}" for m in measurements)]
    rows = [header, ["---"] * len(header)]
    for metric, label in LABELS.items():
        target = f"{TARGETS[metric]:.0%}" if metric in TARGETS else "-"
        rows.append([label, target, *(_format(metric, m["summary"][metric]) for m in measurements)])
    return "\n".join(f"| {' | '.join(row)} |" for row in rows)


def _format(metric: str, value: float | None) -> str:
    """Write a share, a cost or a time."""
    if value is None:
        return "-"
    if metric.endswith("_usd"):
        return f"${value:.5f}"
    return f"{value:.1f} s" if metric.endswith("_seconds") else f"{value:.1%}"


if __name__ == "__main__":
    main()
