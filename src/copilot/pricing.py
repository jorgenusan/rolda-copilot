"""What a question costs. Prices from https://platform.claude.com/docs/en/about-claude/pricing, 16 December 2026."""

from dataclasses import dataclass
from decimal import Decimal

from anthropic.types import Usage


@dataclass(frozen=True, slots=True, kw_only=True)
class Price:
    """US dollars per million tokens. Cache writes are the five-minute ones."""

    input: Decimal
    cache_write: Decimal
    cache_read: Decimal
    output: Decimal


# Haiku 5.5 costs more from 100,000 prompt tokens on. A question stays far below that.
PRICES = {
    "claude-haiku-5-5": Price(
        input=Decimal("0.10"), cache_write=Decimal("0.125"), cache_read=Decimal("0.01"), output=Decimal("0.50")
    ),
    "claude-sonnet-5-5": Price(
        input=Decimal(2), cache_write=Decimal("2.50"), cache_read=Decimal("0.10"), output=Decimal(10)
    ),
}


def cost(model: str, usage: Usage) -> Decimal:
    """Return the US dollars one response costs."""
    price = PRICES[model]
    return (
        usage.input_tokens * price.input
        + (usage.cache_creation_input_tokens or 0) * price.cache_write
        + (usage.cache_read_input_tokens or 0) * price.cache_read
        + usage.output_tokens * price.output
    ) / 1_000_000
