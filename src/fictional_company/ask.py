"""Asks the agent about the fictional company, from the terminal: one question, or a conversation."""

import argparse
import os
from datetime import date

from anthropic import Anthropic

from copilot.agent import Agent, Answer, Conversation
from copilot.pricing import PRICES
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
    arguments = parser.parse_args()

    company, _ = generate(arguments.seed, arguments.reference_date)
    data = FictionalTeamData(limit_company(company, MANAGERS[arguments.manager]))
    conversation = Agent(Anthropic(), arguments.model, data).start()

    if arguments.question:
        _show(conversation.ask(arguments.question), arguments.model, data)
        _decide(conversation, arguments.manager)
        return
    print(f"You manage {', '.join(data.workplaces)}. An empty line ends the conversation.")
    while question := _read():
        _show(conversation.ask(question), arguments.model, data)
        _decide(conversation, arguments.manager)


def _decide(conversation: Conversation, manager: str) -> None:
    """Ask about each proposal. Only a clear yes approves it, and an empty answer leaves it for later."""
    for proposal in conversation.pending:
        reply = _read(f"\nApprove {proposal.id}, {proposal.action}? [y/n/later] ").lower()
        if reply in ("y", "n"):
            decision = conversation.decide(proposal.id, approved=reply == "y", by=manager)
            print(f"  {decision.result}: {decision.detail}")


def _read(prompt: str = "\n> ") -> str:
    """Read a line. The end of the input counts as an empty one."""
    try:
        return input(prompt).strip()
    except EOFError:
        return ""


def _show(answer: Answer, model: str, data: FictionalTeamData) -> None:
    """Print an answer, what it proposes, the tools it used and what it cost."""
    print(answer.text)
    print()
    for proposal in answer.proposals:
        about = " ".join(str(part) for part in (data.names[proposal.person], proposal.day, proposal.request) if part)
        print(f"  [{proposal.id}] {proposal.action}, {about}: {proposal.reason}")
        if proposal.message:
            print(f"       Message: {proposal.message}")
    if answer.proposals:
        print()
    for call in answer.tool_calls:
        print(f"  {call.name}({', '.join(f'{name}={value}' for name, value in call.arguments.items())})")
    print(
        f"  {model}: {answer.requests} requests, {answer.input_tokens} + {answer.output_tokens} tokens, "
        f"${answer.cost_usd:.5f}, {answer.seconds:.1f} s"
    )


if __name__ == "__main__":
    main()
