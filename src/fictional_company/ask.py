"""Asks the agent one question about the fictional company, from the terminal."""

import argparse
import os
from datetime import date

from anthropic import Anthropic

from copilot.agent import Agent
from copilot.pricing import PRICES
from fictional_company.generator import generate
from fictional_company.team_data import FictionalTeamData

DEFAULT_MODEL = "claude-haiku-5-5"


def main() -> None:
    """Read the question, print the answer and then what it took."""
    parser = argparse.ArgumentParser(prog="fictional_company.ask", description=__doc__)
    parser.add_argument("question")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--reference-date", type=date.fromisoformat, default=date(2026, 12, 16))
    parser.add_argument("--model", choices=PRICES, default=os.environ.get("COPILOT_MODEL", DEFAULT_MODEL))
    arguments = parser.parse_args()

    company, _ = generate(arguments.seed, arguments.reference_date)
    answer = Agent(Anthropic(), arguments.model, FictionalTeamData(company)).ask(arguments.question)

    print(answer.text)
    print()
    for call in answer.tool_calls:
        print(f"  {call.name}({', '.join(f'{name}={value}' for name, value in call.arguments.items())})")
    print(
        f"  {arguments.model}: {answer.requests} requests, {answer.input_tokens} + {answer.output_tokens} tokens, "
        f"${answer.cost_usd:.5f}, {answer.seconds:.1f} s"
    )


if __name__ == "__main__":
    main()
