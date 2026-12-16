"""The tools the model can call: their definitions, their input and the small JSON they return."""

import json
from collections.abc import Callable, Sequence
from datetime import date
from typing import Any

from anthropic.types import ToolParam

from copilot.periods import NAMED_PERIODS, InvalidPeriodError, Period, resolve
from copilot.team_data import TeamData, UnknownValueError

MAX_ROWS = 20

_PERSON = {"type": "string", "description": "A person's code, such as E1. Leave it out for everyone."}
_WORKPLACE = {"type": "string", "description": "A workplace's name. Leave it out for all of them."}
_PERIOD = {
    "type": "string",
    "description": (
        f"One of {', '.join(NAMED_PERIODS)}; or a day as YYYY-MM-DD; or a range as YYYY-MM-DD/YYYY-MM-DD. "
        "Weeks run from Monday to Sunday. Use a name whenever one fits."
    ),
}


class ToolError(Exception):
    """A call the model can correct. The message says how."""


class Tools:
    """Runs the model's calls against a team's data."""

    def __init__(self, data: TeamData) -> None:
        """Connect the tools to the data they read."""
        self._data = data
        self._handlers: dict[str, Callable[[dict[str, Any]], dict[str, Any]]] = {
            "find_open_days": self._find_open_days,
        }

    definitions: Sequence[ToolParam] = (
        {
            "name": "find_open_days",
            "description": (
                "Past days that someone started and never closed, because the clock-out is missing. Oldest first. "
                "Use it for questions about open, unclosed or unfinished days. Today is never included."
            ),
            "strict": True,
            "input_schema": {
                "type": "object",
                "properties": {
                    "person": _PERSON,
                    "workplace": _WORKPLACE,
                    "period": _PERIOD
                    | {"description": f"{_PERIOD['description']} Leave it out for the whole history."},
                },
                "required": [],
                "additionalProperties": False,
            },
        },
    )

    def run(self, name: str, arguments: dict[str, Any]) -> str:
        """Run one call.

        Args:
            name (str): The tool the model chose.
            arguments (dict[str, Any]): What the model sent.

        Returns:
            str: The result, as JSON.

        Raises:
            ToolError: If the tool or one of its values does not exist.
        """
        if name not in self._handlers:
            raise ToolError(f"There is no tool called {name!r}. The tools are: {', '.join(self._handlers)}.")
        try:
            result = self._handlers[name](arguments)
        except (InvalidPeriodError, UnknownValueError) as error:
            raise ToolError(str(error)) from error
        return json.dumps(result, ensure_ascii=False)

    def _find_open_days(self, arguments: dict[str, Any]) -> dict[str, Any]:
        """List the open days."""
        period = self._period(arguments)
        days = self._data.find_open_days(
            person=arguments.get("person"), workplace=arguments.get("workplace"), period=period
        )
        return _dates(period) | _rows(
            [{"person": day.person, "workplace": day.workplace, "day": _day(day.day)} for day in days]
        )

    def _period(self, arguments: dict[str, Any]) -> Period | None:
        """Resolve the period of a call, if it has one."""
        return resolve(arguments["period"], self._data.today) if "period" in arguments else None


def _rows(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Return the total and the first rows."""
    return {"total": len(rows), "shown": min(len(rows), MAX_ROWS), "rows": rows[:MAX_ROWS]}


def _dates(period: Period | None) -> dict[str, Any]:
    """Tell the model which dates its period stood for."""
    return {} if period is None else {"first_day": _day(period.first_day), "last_day": _day(period.last_day)}


def _day(day: date) -> str:
    """Write a day with its weekday, so that the model does not work it out."""
    return f"{day:%A} {day.isoformat()}"
