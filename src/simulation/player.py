"""A model that plays a person, and the conversation it holds with the agent."""

from dataclasses import dataclass, field
from decimal import Decimal

from anthropic import Anthropic
from anthropic.types import MessageParam

from copilot.agent import Answer, Conversation
from copilot.pricing import cost

MAX_TOKENS = 4000
# What a player writes when there is nothing else to say.
END = "END"


class Player:
    """Someone who talks to the agent in their own words."""

    def __init__(self, client: Anthropic, model: str, instructions: str) -> None:
        """Prepare a player.

        Args:
            client (Anthropic): The API client.
            model (str): The model that plays the part.
            instructions (str): Who they are, what they want and how they write.
        """
        self._client = client
        self._model = model
        self._instructions = instructions
        self._messages: list[MessageParam] = [{"role": "user", "content": "Write your first message."}]
        self.cost_usd = Decimal(0)

    def write(self) -> str | None:
        """Write the next message, or None if they have finished or the model does not want to go on."""
        response = self._client.messages.create(
            model=self._model,
            max_tokens=MAX_TOKENS,
            system=self._instructions,
            messages=self._messages,
            output_config={"effort": "low"},
            cache_control={"type": "ephemeral"},
        )
        self.cost_usd += cost(self._model, response.usage)
        text = "\n".join(block.text for block in response.content if block.type == "text").strip()
        if response.stop_reason != "end_turn" or not text or text.strip(".") == END:
            return None
        self._messages.append({"role": "assistant", "content": response.content})
        return text

    def read(self, text: str) -> None:
        """Take in what came back."""
        self._messages.append({"role": "user", "content": text})


@dataclass(slots=True, kw_only=True)
class Exchange:
    """Everything that was said, and what it cost."""

    written: list[str] = field(default_factory=list)
    answers: list[Answer] = field(default_factory=list)
    cost_usd: Decimal = Decimal(0)

    @property
    def transcript(self) -> list[dict[str, str]]:
        """The conversation, to read it later."""
        return [
            {"person": written, "agent": answer.text}
            for written, answer in zip(self.written, self.answers, strict=True)
        ]


def talk(player: Player, conversation: Conversation, *, max_turns: int) -> Exchange:
    """Let a player talk to the agent until they finish.

    Args:
        player (Player): The person.
        conversation (Conversation): The agent's side.
        max_turns (int): How many messages the player may write.

    Returns:
        Exchange: What was said, with the cost of both sides.
    """
    exchange = Exchange()
    for _ in range(max_turns):
        written = player.write()
        if written is None:
            break
        answer = conversation.ask(written)
        exchange.written.append(written)
        exchange.answers.append(answer)
        player.read(_as_seen(answer))
    exchange.cost_usd = player.cost_usd + sum((answer.cost_usd for answer in exchange.answers), Decimal(0))
    return exchange


def _as_seen(answer: Answer) -> str:
    """Write an answer as the screen shows it, with its proposals."""
    proposals = [
        f"[{proposal.id}, waiting for approval] {proposal.action}: {proposal.reason} {proposal.message or ''}"
        for proposal in answer.proposals
    ]
    return "\n".join([answer.text, *proposals])
