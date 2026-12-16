"""The tools the model can call: their definitions, their input and the small JSON they return."""

import json
from collections.abc import Callable, Iterable, Sequence
from datetime import date
from typing import Any

from anthropic.types import ToolParam

from copilot.periods import NAMED_PERIODS, InvalidPeriodError, Period, resolve
from copilot.team_data import AbsenceKind, AbsenceStatus, Hours, Presence, TeamData, UnknownValueError, WorkedDay

MAX_ROWS = 20

PERSON = {"type": "string", "description": "A person's code, such as E1. Leave it out for everyone."}
WORKPLACE = {"type": "string", "description": "A workplace's name. Leave it out for all of them."}
PERIOD_FORMAT = (
    f"One of {', '.join(NAMED_PERIODS)}; or a day as YYYY-MM-DD; or a range as YYYY-MM-DD/YYYY-MM-DD. "
    "Weeks run from Monday to Sunday. Use a name whenever one fits."
)
PAST_PERIOD = {"type": "string", "description": f"{PERIOD_FORMAT} Leave it out for the whole history."}
ANY_PERIOD = {"type": "string", "description": f"{PERIOD_FORMAT} Leave it out for every date, past and future."}

ORDERS: dict[str, Callable[[Hours], int]] = {
    "lowest_balance": lambda hours: hours.worked_seconds - hours.expected_seconds,
    "highest_balance": lambda hours: hours.expected_seconds - hours.worked_seconds,
    "most_worked": lambda hours: -hours.worked_seconds,
    "least_worked": lambda hours: hours.worked_seconds,
}


def _definition(name: str, description: str, properties: dict[str, Any]) -> ToolParam:
    """Describe a tool whose arguments are all optional."""
    return {
        "name": name,
        "description": description,
        "strict": True,
        "input_schema": {
            "type": "object",
            "properties": properties,
            "required": [],
            "additionalProperties": False,
        },
    }


DEFINITIONS: Sequence[ToolParam] = (
    _definition(
        "get_team_overview",
        "Where everyone is right now: who is working, who is on a break, who is late, who is expected later today and "
        "who is away on approved leave. `at` is the local time they started, or the time they are expected.",
        {"workplace": WORKPLACE},
    ),
    _definition(
        "find_open_days",
        "Past days that someone started and never closed, because the clock-out is missing. Oldest first. "
        "Use it for questions about open, unclosed or unfinished days. Today is never included.",
        {"person": PERSON, "workplace": WORKPLACE, "period": PAST_PERIOD},
    ),
    _definition(
        "get_hours_summary",
        "Expected hours, worked hours and balance (worked minus expected) of a period: in total, by workplace and by "
        "person. It also lists the unusually long days and the working days on which someone did not clock in at all. "
        "It counts up to yesterday, because today is not over. An open day counts as no worked time.",
        {
            "person": PERSON,
            "workplace": WORKPLACE,
            "period": PAST_PERIOD,
            "order_by": {
                "type": "string",
                "enum": list(ORDERS),
                "description": "How to order the people. Leave it out for lowest_balance.",
            },
        },
    ),
    _definition(
        "list_absences",
        "Vacation and sick leave, past and future, with their dates and whether each is approved, pending or rejected. "
        "Someone is only away if the absence is approved. The reason is a text written by the employee.",
        {
            "person": PERSON,
            "workplace": WORKPLACE,
            "period": ANY_PERIOD,
            "status": {
                "type": "string",
                "enum": [status.value for status in AbsenceStatus],
                "description": "Leave it out for all of them.",
            },
        },
    ),
)


class ToolError(Exception):
    """A call the model can correct. The message says how."""


class Tools:
    """Runs the model's calls against a team's data."""

    def __init__(self, data: TeamData) -> None:
        """Connect the tools to the data they read."""
        self._data = data
        self._handlers: dict[str, Callable[[dict[str, Any]], dict[str, Any]]] = {
            "get_team_overview": self._get_team_overview,
            "find_open_days": self._find_open_days,
            "get_hours_summary": self._get_hours_summary,
            "list_absences": self._list_absences,
        }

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

    def _get_team_overview(self, arguments: dict[str, Any]) -> dict[str, Any]:
        """Tell where everyone is right now."""
        overview = self._data.team_overview(workplace=arguments.get("workplace"))
        return {
            "now": f"{_day(overview.now.date())} {overview.now:%H:%M}",
            "working": _presences(overview.working),
            "on_break": _presences(overview.on_break),
            "late": _presences(overview.late),
            "expected_later": _presences(overview.expected_later),
            "away": _rows(overview.away),
        }

    def _find_open_days(self, arguments: dict[str, Any]) -> dict[str, Any]:
        """List the open days."""
        period = self._past(arguments)
        if period is None:
            return self._nothing_recorded()
        days = self._data.find_open_days(
            person=arguments.get("person"), workplace=arguments.get("workplace"), period=period
        )
        return _dates(period) | _rows(
            {"person": day.person, "workplace": day.workplace, "day": _day(day.day)} for day in days
        )

    def _get_hours_summary(self, arguments: dict[str, Any]) -> dict[str, Any]:
        """Add up the hours of a period."""
        period = self._past(arguments)
        if period is None:
            return self._nothing_recorded()
        summary = self._data.hours_summary(
            person=arguments.get("person"), workplace=arguments.get("workplace"), period=period
        )
        total = Hours(
            name="total",
            expected_seconds=sum(hours.expected_seconds for hours in summary.people),
            worked_seconds=sum(hours.worked_seconds for hours in summary.people),
        )
        people = sorted(summary.people, key=ORDERS[arguments.get("order_by", "lowest_balance")])
        return _dates(period) | {
            "total": _hours(total),
            "workplaces": [{"workplace": hours.name} | _hours(hours) for hours in summary.workplaces],
            "people_with_negative_balance": sum(hours.worked_seconds < hours.expected_seconds for hours in people),
            "people": _rows({"person": hours.name} | _hours(hours) for hours in people),
            "unusually_long_days": _worked_days(summary.long_days),
            "days_without_clock_in": _worked_days(summary.days_without_clock_in),
        }

    def _list_absences(self, arguments: dict[str, Any]) -> dict[str, Any]:
        """List the absences. The reason for a sick leave is health data, so it is never sent."""
        period = resolve(arguments["period"], self._data.today) if "period" in arguments else None
        status = AbsenceStatus(arguments["status"]) if "status" in arguments else None
        absences = self._data.list_absences(
            person=arguments.get("person"), workplace=arguments.get("workplace"), period=period, status=status
        )
        return ({} if period is None else _dates(period)) | _rows(
            {
                "person": absence.person,
                "workplaces": list(absence.workplaces),
                "kind": absence.kind,
                "status": absence.status,
                "first_day": _day(absence.first_day),
                "last_day": _day(absence.last_day),
                "calendar_days": (absence.last_day - absence.first_day).days + 1,
            }
            | ({} if absence.kind is AbsenceKind.SICK_LEAVE else {"reason_written_by_employee": absence.reason})
            for absence in absences
        )

    def _past(self, arguments: dict[str, Any]) -> Period | None:
        """Return the part of the period that has records, or None if it has none."""
        history = self._data.history
        if "period" not in arguments:
            return history
        period = resolve(arguments["period"], self._data.today)
        first_day, last_day = max(period.first_day, history.first_day), min(period.last_day, history.last_day)
        return Period(first_day, last_day) if first_day <= last_day else None

    def _nothing_recorded(self) -> dict[str, Any]:
        """Say that the period has no records, which is not the same as finding nothing in it."""
        history = self._data.history
        return {
            "no_records": f"There are no finished days on record in that period. The records run from "
            f"{_day(history.first_day)} to {_day(history.last_day)}."
        }


def _rows(rows: Iterable[Any]) -> dict[str, Any]:
    """Return the total and the first rows."""
    rows = list(rows)
    return {"total": len(rows), "shown": min(len(rows), MAX_ROWS), "rows": rows[:MAX_ROWS]}


def _presences(presences: Sequence[Presence]) -> dict[str, Any]:
    """Write people with the time that matters for each."""
    return _rows({"person": p.person, "workplace": p.workplace, "at": f"{p.at:%H:%M}"} for p in presences)


def _worked_days(days: Sequence[WorkedDay]) -> dict[str, Any]:
    """Write days with the time worked."""
    return _rows(
        {"person": d.person, "workplace": d.workplace, "day": _day(d.day), "worked": duration(d.worked_seconds)}
        for d in days
    )


def _hours(hours: Hours) -> dict[str, str]:
    """Write the three figures of a person, a workplace or the total."""
    return {
        "expected": duration(hours.expected_seconds),
        "worked": duration(hours.worked_seconds),
        "balance": duration(hours.worked_seconds - hours.expected_seconds),
    }


def duration(seconds: int) -> str:
    """Write a duration to the nearest minute, such as `-3 h 07 min`."""
    hours, minutes = divmod((abs(seconds) + 30) // 60, 60)
    sign = "-" if seconds < 0 and (hours or minutes) else ""
    return f"{sign}{hours} h {minutes:02} min"


def _dates(period: Period) -> dict[str, Any]:
    """Tell the model which days were looked at."""
    return {"first_day": _day(period.first_day), "last_day": _day(period.last_day)}


def _day(day: date) -> str:
    """Write a day with its weekday, so that the model does not work it out."""
    return f"{day:%A} {day.isoformat()}"
