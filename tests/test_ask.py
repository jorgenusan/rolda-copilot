"""The terminal, from the first line to the approval."""

import sys
from collections.abc import Iterator

import pytest
from conftest import ScriptedClient, message, text

from copilot.team_data import AbsenceStatus
from fictional_company import ask
from fictional_company.models import Company


def test_a_conversation_in_the_terminal(
    company: Company, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Ask, see the proposal with its real dates, approve it and leave with an empty line."""
    request = next(absence for absence in company.absences if absence.status is AbsenceStatus.PENDING)
    arguments = {"action": "approve_absence", "person": request.person_id, "day": None, "request": request.id}
    tool_call = {"type": "tool_use", "id": "toolu_1", "name": "propose_action"}
    proposing = tool_call | {"input": arguments | {"reason": "It is pending.", "message": None}}
    replies = [message(proposing, stop_reason="tool_use"), message(text("Ready for you."))]
    typed: Iterator[str] = iter(["Approve it.", "y", ""])
    monkeypatch.setattr(ask, "Anthropic", lambda: ScriptedClient(lambda index: replies[index]))
    monkeypatch.setattr("builtins.input", lambda prompt: next(typed))
    monkeypatch.setattr(sys, "argv", ["ask"])

    ask.main()

    shown = capsys.readouterr().out
    assert "Ready for you." in shown
    assert f"{request.first_day} to {request.last_day}" in shown
    assert "done: The request is now approved." in shown


def test_the_conversation_ends_when_the_money_is_spent(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """There is a second question waiting, and nobody asks it."""
    typed: Iterator[str] = iter(["Who is late?", "And now?"])
    monkeypatch.setattr(ask, "Anthropic", lambda: ScriptedClient(lambda index: message(text("Nobody."))))
    monkeypatch.setattr("builtins.input", lambda prompt: next(typed))
    monkeypatch.setattr(sys, "argv", ["ask", "--max-cost", "0.0001"])
    ask.main()
    assert "is spent" in capsys.readouterr().out
    assert next(typed) == "And now?"


def test_a_single_question(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    """The way the README shows it, as Raquel."""
    monkeypatch.setattr(ask, "Anthropic", lambda: ScriptedClient(lambda index: message(text("Nobody."))))
    monkeypatch.setattr(sys, "argv", ["ask", "Who is late?", "--as", "raquel"])
    ask.main()
    assert capsys.readouterr().out.startswith("Nobody.")
