"""Asks the agent about the fictional company, from the terminal: one question, or a conversation."""

import argparse
import os
from datetime import date
from decimal import Decimal

from anthropic import Anthropic

from copilot.agent import Agent, Answer, Conversation
from copilot.pricing import PRICES
from copilot.proposals import Proposal
from fictional_company.generator import generate
from fictional_company.permissions import MANAGERS, OWNER, limit_company
from fictional_company.team_data import FictionalTeamData

DEFAULT_MODEL = "claude-haiku-5-5"


def main() -> None:
    """Read the questions, and print each answer and what it took."""
    parser = argparse.ArgumentParser(prog="fictional_company.ask", description=__doc__)
    parser.add_argument("question", nargs="?", help="without it, a conversation starts")
    parser.add_argument("--as", dest="manager", choices=MANAGERS, default=OWNER, help="who is asking")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--reference-date", type=date.fromisoformat, default=date(2026, 12, 16))
    parser.add_argument("--model", choices=PRICES, default=os.environ.get("COPILOT_MODEL", DEFAULT_MODEL))
    parser.add_argument("--max-cost", type=Decimal, default=Decimal(1), help="US dollars after which it stops")
    arguments = parser.parse_args()

    company, _ = generate(arguments.seed, arguments.reference_date)
    data = FictionalTeamData(limit_company(company, MANAGERS[arguments.manager]))
    conversation = Agent(Anthropic(), arguments.model, data).start()

    if arguments.question:
        _show(conversation.ask(arguments.question), arguments.model)
        _decide(conversation, arguments.manager, data)
        return
    print(f"You manage {', '.join(data.workplaces)}. An empty line ends the conversation.")
    while question := _read():
        _show(conversation.ask(question), arguments.model)
        _decide(conversation, arguments.manager, data)
        if conversation.spent_usd >= arguments.max_cost:
            print(f"The ${arguments.max_cost} for this conversation is spent.")
            return


def _decide(conversation: Conversation, manager: str, data: FictionalTeamData) -> None:
    """Ask about each proposal. Only a clear yes approves it, and an empty answer leaves it for later."""
    for proposal in conversation.pending:
        print(f"\n[{proposal.id}] {proposal.action}: {data.names[proposal.person]}, {_when(proposal)}")
        print(f"  Why: {proposal.reason}")
        if proposal.message:
            print(f"  Message: {proposal.message}")
        reply = _read("  Approve? [y/n/later] ").lower()
        if reply in ("y", "n"):
            decision = conversation.decide(proposal.id, approved=reply == "y", by=manager)
            print(f"  {decision.result}: {decision.detail}")


def _when(proposal: Proposal) -> str:
    """Write the dates from the data, whatever the model says in its reason."""
    if proposal.absence:
        return f"{proposal.absence.kind}, {proposal.absence.first_day} to {proposal.absence.last_day}"
    return str(proposal.day or "their hours in general")


def _read(prompt: str = "\n> ") -> str:
    """Read a line. The end of the input counts as an empty one."""
    try:
        return input(prompt).strip()
    except EOFError:
        return ""


def _show(answer: Answer, model: str) -> None:
    """Print an answer, the tools it used and what it cost."""
    print(answer.text)
    print()
    for call in answer.tool_calls:
        print(f"  {call.name}({', '.join(f'{name}={value}' for name, value in call.arguments.items())})")
    print(
        f"  {model}: {answer.requests} requests, {answer.input_tokens} + {answer.output_tokens} tokens, "
        f"${answer.cost_usd:.5f}, {answer.seconds:.1f} s"
    )


if __name__ == "__main__":
    main()
