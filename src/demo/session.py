"""One conversation told as events, which is what the page draws, live or recorded."""

from collections.abc import Callable
from decimal import Decimal
from time import perf_counter
from typing import Any

from anthropic import Anthropic

from copilot.agent import Agent, ToolCall
from copilot.proposals import Proposal
from fictional_company.models import Company
from fictional_company.permissions import MANAGERS, limit_company
from fictional_company.team_data import FictionalTeamData

Event = dict[str, Any]


class Session:
    """Someone talking to the agent about the fictional company.

    Every text goes twice: `text` as the person reads it and `sent` as the model does, with codes instead of names.
    """

    def __init__(self, client: Anthropic, model: str, company: Company, manager: str) -> None:
        """Start a conversation.

        Args:
            client (Anthropic): The API client.
            model (str): The agent's model.
            company (Company): The whole company. What is approved changes only this conversation's copy.
            manager (str): One of `MANAGERS`, which decides what they can see.
        """
        self.data = FictionalTeamData(limit_company(company, MANAGERS[manager]))
        self.model = model
        self.manager = manager
        self._conversation = Agent(client, model, self.data).start()

    def ask(self, question: str, emit: Callable[[Event], None]) -> None:
        """Ask a question and tell everything that happens until the answer.

        Args:
            question (str): What the person wrote.
            emit (Callable[[Event], None]): Receives each event as it happens.
        """
        started = perf_counter()

        def seconds() -> float:
            return round(perf_counter() - started, 2)

        show = self._conversation.names.show

        def on_call(call: ToolCall) -> None:
            emit(
                {
                    "type": "call",
                    "at": seconds(),
                    "tool": call.name,
                    "arguments": call.arguments,
                    "shown_arguments": {
                        name: show(value) if isinstance(value, str) else value for name, value in call.arguments.items()
                    },
                    "failed": call.failed,
                    "sent": call.result,
                    "text": show(call.result),
                }
            )

        emit({"type": "question", "at": 0.0, "text": question, "sent": self._conversation.names.hide(question)})
        answer = self._conversation.ask(question, on_call)
        emit(
            {
                "type": "answer",
                "at": seconds(),
                "outcome": answer.outcome,
                "text": answer.text,
                "sent": self._conversation.names.hide(answer.text),
                "discarded_because": answer.discarded_because,
                "proposals": [self._proposal(proposal) for proposal in answer.proposals],
                "requests": answer.requests,
                "input_tokens": answer.input_tokens,
                "output_tokens": answer.output_tokens,
                "cost_usd": float(answer.cost_usd),
            }
        )

    @property
    def spent_usd(self) -> Decimal:
        """What the conversation has cost so far."""
        return self._conversation.spent_usd

    def decide(self, proposal_id: str, *, approved: bool) -> Event:
        """Carry out a proposal or turn it down, and tell what came of it.

        Raises:
            KeyError: If there is no such proposal, or it was already decided.
        """
        decision = self._conversation.decide(proposal_id, approved=approved, by=self.manager)
        return {
            "type": "decision",
            "at": 0.0,
            "proposal": proposal_id,
            "approved": approved,
            "result": decision.result,
            "detail": decision.detail,
        }

    def _proposal(self, proposal: Proposal) -> Event:
        """Write a proposal with the real name, and the dates from the data."""
        absence = proposal.absence
        return {
            "id": proposal.id,
            "action": proposal.action,
            "person": self.data.names[proposal.person],
            "first_day": (absence.first_day if absence else proposal.day),
            "last_day": (absence.last_day if absence else proposal.day),
            "reason": proposal.reason,
            "message": proposal.message,
        }
