"""Serves the demo on this machine, or records the runs that the published page plays."""

import argparse
from datetime import date
from decimal import Decimal
from pathlib import Path

from anthropic import Anthropic

from copilot.pricing import PRICES
from demo.record import record
from demo.server import serve
from fictional_company.generator import generate

PAGE = Path(__file__).parents[2] / "docs"


def main() -> None:
    """Read the arguments and run one of the two commands."""
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--model", choices=PRICES, default="claude-haiku-5-5")
    common.add_argument("--seed", type=int, default=1)
    common.add_argument("--reference-date", type=date.fromisoformat, default=date(2026, 12, 16))
    common.add_argument("--max-cost", type=Decimal, default=Decimal(1), help="US dollars after which it stops")

    parser = argparse.ArgumentParser(prog="demo", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    live = commands.add_parser("serve", parents=[common], help="talk to the agent in the browser, with your own key")
    live.add_argument("--port", type=int, default=8321)
    runs = commands.add_parser("record", parents=[common], help="record the runs again, which costs a few cents")
    runs.add_argument("--only", help="the name of one run")
    arguments = parser.parse_args()

    company, _ = generate(arguments.seed, arguments.reference_date)
    if arguments.command == "serve":
        serve(Anthropic(), arguments.model, company, PAGE, port=arguments.port, max_cost=arguments.max_cost)
    else:
        record(Anthropic(), arguments.model, company, PAGE / "runs", max_cost=arguments.max_cost, only=arguments.only)


if __name__ == "__main__":
    main()
