"""A fictional company and a model that follows a script, so that no test calls the real API."""

import json
from collections.abc import Callable
from copy import deepcopy
from datetime import date
from types import SimpleNamespace
from typing import Any

import pytest
from anthropic.types import Message

from copilot.tools import DEFINITIONS
from fictional_company.answers import Answers
from fictional_company.generator import generate
from fictional_company.models import Company


@pytest.fixture(autouse=True)
def no_credentials(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make sure no test could reach the real API."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", "not-a-key")
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "http://127.0.0.1:9")


@pytest.fixture(scope="session")
def generated() -> tuple[Company, Answers]:
    """Return one company and its answers."""
    return generate(1, date(2026, 12, 16))


@pytest.fixture(scope="session")
def company(generated: tuple[Company, Answers]) -> Company:
    """Return the company."""
    return generated[0]


@pytest.fixture(scope="session")
def answers(generated: tuple[Company, Answers]) -> Answers:
    """Return the correct answers."""
    return generated[1]


def message(*content: dict[str, Any], stop_reason: str = "end_turn") -> Message:
    """Build a response of the API."""
    return Message.model_validate(
        {
            "id": "msg_1",
            "type": "message",
            "role": "assistant",
            "model": "claude-haiku-5-5",
            "content": list(content),
            "stop_reason": stop_reason,
            "stop_sequence": None,
            "usage": {
                "input_tokens": 1000,
                "output_tokens": 100,
                "cache_creation_input_tokens": 2000,
                "cache_read_input_tokens": 3000,
            },
        }
    )


def text(content: str) -> dict[str, Any]:
    """Build a piece of text."""
    return {"type": "text", "text": content}


def complete(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    """Fill in the arguments a call does not mention, as strict mode makes the model do."""
    schema = next((tool["input_schema"] for tool in DEFINITIONS if tool["name"] == name), {"properties": {}})
    defaults = {"order_by": "lowest_balance", "status": "any", "kind": "any"}
    return {argument: defaults.get(argument) for argument in schema["properties"]} | arguments


def call(name: str, **arguments: Any) -> dict[str, Any]:
    """Build a tool call."""
    return {"type": "tool_use", "id": f"toolu_{name}", "name": name, "input": complete(name, arguments)}


class ScriptedClient:
    """Stands in for the API client: answers what it is told and keeps what it was sent."""

    def __init__(self, reply: Callable[[int], Message]) -> None:
        """Take a function that gives the response to each request, counted from 0."""
        self.requests: list[dict[str, Any]] = []
        self._reply = reply
        self.messages = SimpleNamespace(create=self._create)

    def _create(self, **request: Any) -> Message:
        """Keep the request as it was at this moment and answer it."""
        self.requests.append(deepcopy(request))
        return self._reply(len(self.requests) - 1)

    @property
    def sent(self) -> str:
        """Everything the model was sent, as text."""
        return json.dumps(self.requests, default=lambda value: value.model_dump(), ensure_ascii=False)
