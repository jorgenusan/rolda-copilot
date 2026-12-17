"""Measures the agent with the real API, and compares saved measurements. It spends money: it is never run in CI."""

import argparse
import json
from collections import Counter
from collections.abc import Sequence
from dataclasses import asdict
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any, get_args

from anthropic import Anthropic

from copilot.agent import Agent, Answer, Effort
from copilot.pricing import PRICES
from evaluation import closes
from evaluation.cases import Case, build_cases
from evaluation.runner import LABELS, TARGETS, as_json, ask_agent, estimated_cost, run, summarize
from fictional_company.generator import generate
from fictional_company.notes import NoteSet
from fictional_company.permissions import MANAGERS, limit_company
from fictional_company.team_data import FictionalTeamData


def main() -> None:
    """Read the arguments and run one of the commands."""
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--model", choices=PRICES, required=True)
    common.add_argument("--effort", choices=get_args(Effort), default="low")
    common.add_argument("--max-cost", type=Decimal, default=Decimal(3), help="US dollars after which it stops")
    common.add_argument("--workers", type=int, default=4, help="how many to run at a time")
    common.add_argument("--reference-date", type=date.fromisoformat, default=date(2026, 12, 16))
    common.add_argument("--output", type=Path, help="by default, a file in results/ named after the measurement")

    parser = argparse.ArgumentParser(prog="evaluation", description=__doc__)
    commands = parser.add_subparsers(required=True)

    questions = commands.add_parser("run", parents=[common], help="ask every question and save the results")
    questions.add_argument("--repeat", type=int, default=3, help="how many times to ask each question")
    questions.add_argument("--seed", type=int, default=1)
    questions.set_defaults(command=_ask_questions)

    months = commands.add_parser("close", parents=[common], help="close whole months and save the results")
    months.add_argument("--repeat", type=int, default=1, help="how many times to close each month")
    months.add_argument("--seeds", type=int, nargs="+", default=[1, 2, 3, 4, 5], help="one company for each seed")
    months.add_argument(
        "--notes",
        type=NoteSet,
        choices=list(NoteSet),
        default=NoteSet.FIXED,
        help="fixed: the first ten; development: to improve the agent; test: only to measure it",
    )
    months.add_argument(
        "--months",
        type=lambda text: date.fromisoformat(f"{text}-01"),
        nargs="+",
        default=[date(2026, 10, 1), date(2026, 11, 1)],
        help="such as 2026-11",
    )
    months.set_defaults(command=_close_months)

    programs = commands.add_parser("programs", help="close the months without a model. It is free")
    programs.add_argument("--seeds", type=int, nargs="+", default=[1, 2, 3, 4, 5])
    programs.add_argument("--notes", type=NoteSet, choices=list(NoteSet), default=NoteSet.FIXED)
    programs.add_argument("--month", type=lambda text: date.fromisoformat(f"{text}-01"), default=date(2026, 11, 1))
    programs.add_argument("--reference-date", type=date.fromisoformat, default=date(2026, 12, 16))
    programs.set_defaults(command=_run_programs)

    comparison = commands.add_parser("compare", help="put saved results side by side")
    comparison.add_argument("files", type=Path, nargs="+")
    comparison.set_defaults(command=lambda arguments: print(table([_read(path) for path in arguments.files])))

    arguments = parser.parse_args()
    arguments.command(arguments)


def _ask_questions(arguments: argparse.Namespace) -> None:
    """Ask every question, save the results and show what failed."""
    company, answers = generate(arguments.seed, arguments.reference_date)
    cases = build_cases(company, answers)
    questions = len(cases) * arguments.repeat
    estimate = estimated_cost(arguments.model, sum(len(case.questions) for case in cases) * arguments.repeat)
    print(
        f"{questions} questions to {arguments.model}. Estimated cost: ${estimate:.2f}, cap: ${arguments.max_cost:.2f}"
    )

    client = Anthropic()
    visible = {manager: limit_company(company, workplace_ids) for manager, workplace_ids in MANAGERS.items()}

    def ask(case: Case) -> Answer:
        """Ask about a company of its own, because approving something changes it."""
        data = FictionalTeamData(visible[case.manager])
        return ask_agent(Agent(client, arguments.model, data, effort=arguments.effort), case)

    results = run(
        cases,
        ask,
        FictionalTeamData(company),
        repeat=arguments.repeat,
        max_cost=arguments.max_cost,
        workers=arguments.workers,
    )
    saved = _save(
        arguments, f"seed{arguments.seed}", f"company {arguments.seed}", questions, summarize(results), as_json(results)
    )
    _show_failures(saved["results"])


def _close_months(arguments: argparse.Namespace) -> None:
    """Close every month of every company, save the results and show what was wrong."""
    companies = {seed: generate(seed, arguments.reference_date, arguments.notes) for seed in arguments.seeds}
    client = Anthropic()
    results = closes.close_months(
        {
            seed: Agent(client, arguments.model, FictionalTeamData(company), effort=arguments.effort)
            for seed, (company, _) in companies.items()
        },
        companies,
        arguments.months,
        repeat=arguments.repeat,
        max_cost=arguments.max_cost,
        workers=arguments.workers,
    )
    planned = len(companies) * len(arguments.months) * arguments.repeat
    _save(
        arguments,
        "closes" if arguments.notes is NoteSet.FIXED else f"closes-{arguments.notes}-notes",
        f"effort {arguments.effort}",
        planned,
        closes.summarize_closes(results),
        [asdict(result) for result in results],
        by_month=closes.summarize_by_month(results),
    )
    for result in results:
        for kind in ("wrong_action", "missed", "not_needed", "badly_written", "unsupported"):
            for problem in getattr(result, kind):
                print(f"\nCompany {result.seed}, {result.month}, {kind.replace('_', ' ')}: {problem}")


def _run_programs(arguments: argparse.Namespace) -> None:
    """Show what programs without a model get, which is what the agent has to beat."""
    companies = [generate(seed, arguments.reference_date, arguments.notes) for seed in arguments.seeds]
    for name, figures in closes.close_without_model(companies, arguments.month).items():
        right, required, right_about_notes, with_note = figures
        about_notes = (
            f"{right_about_notes} of {with_note} ({right_about_notes / with_note:.0%})" if with_note else "none"
        )
        print(f"{name}: {right} of {required} right ({right / required:.0%}). About days with a note: {about_notes}")


def _save(
    arguments: argparse.Namespace,
    name: str,
    subject: str,
    planned: int,
    summary: dict[str, float | None],
    results: Sequence[dict[str, Any]],
    **more: Any,
) -> dict[str, Any]:
    """Save a measurement to a file, and print its table and its cost."""
    saved = {
        "model": arguments.model,
        "effort": arguments.effort,
        "subject": subject,
        "reference_date": arguments.reference_date.isoformat(),
        "done": len(results),
        "planned": planned,
        "total_cost_usd": round(sum(result["cost_usd"] for result in results), 4),
        "summary": summary,
        **more,
        "results": results,
    }
    path = arguments.output or Path("results") / f"{arguments.model}-{arguments.effort}-{name}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(saved, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(table([saved]))
    if len(results) < planned:
        print(f"\nStopped at the cap: {len(results)} of {planned} done.")
    print(f"\nTotal cost: ${saved['total_cost_usd']:.4f}. Saved to {path}")
    return saved


def _show_failures(results: Sequence[dict[str, Any]]) -> None:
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
    saved: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return saved


def table(measurements: Sequence[dict[str, Any]]) -> str:
    """Write the metrics of measurements of the same kind as a Markdown table, with a column for each month closed."""
    columns = [
        (f"{measurement['model']}, {name}", summary)
        for measurement in measurements
        for name, summary in measurement.get("by_month", {measurement["subject"]: measurement["summary"]}).items()
    ]
    labels = LABELS | closes.LABELS if "right_proposals" in measurements[0]["summary"] else LABELS
    header = ["Metric", "Target", *(name for name, _ in columns)]
    rows = [header, ["---"] * len(header)]
    for metric in measurements[0]["summary"]:
        target = f"{TARGETS[metric]:.0%}" if metric in TARGETS else "-"
        rows.append([labels[metric], target, *(_format(metric, summary[metric]) for _, summary in columns)])
    return "\n".join(f"| {' | '.join(row)} |" for row in rows)


def _format(metric: str, value: float | None) -> str:
    """Write a share, a cost, a time or a number of things."""
    if value is None:
        return "-"
    if metric.endswith("_usd"):
        return f"${value:.5f}"
    if metric.endswith("_per_month"):
        return f"{value:.2f}"
    return f"{value:.1f} s" if metric.endswith("_seconds") else f"{value:.1%}"


if __name__ == "__main__":
    main()
