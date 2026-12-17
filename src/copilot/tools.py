"""The tools that read: their definitions, their input and the small JSON they return."""

import json
from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from datetime import date
from typing import Any

from anthropic.types import ToolParam

from copilot.definitions import ToolError, check_arguments, define
from copilot.periods import NAMED_PERIODS, InvalidPeriodError, Period, resolve
from copilot.team_data import (
    Absence,
    AbsenceKind,
    AbsenceStatus,
    Hours,
    PersonDay,
    PersonDayDetail,
    Presence,
    TeamData,
    UnknownValueError,
    WorkedDay,
)

MAX_ROWS = 20
# The days of one person are only useful together, and a month of them still fits.
MAX_PERSON_DAYS = 31

PERSON = {"type": ["string", "null"], "description": "A person, written as E1, or null for everyone."}
WORKPLACE = {"type": ["string", "null"], "description": "A workplace's name, or null for all of them."}
PERIOD_FORMAT = (
    f"One of {', '.join(NAMED_PERIODS)}; or a day as YYYY-MM-DD; or a range as YYYY-MM-DD/YYYY-MM-DD. "
    "Weeks run from Monday to Sunday. Use a name whenever one fits."
)
PAST_PERIOD = {
    "type": ["string", "null"],
    "description": f"{PERIOD_FORMAT} Null, when the question gives no dates, for the whole history.",
}
ANY_PERIOD = {
    "type": ["string", "null"],
    "description": f"{PERIOD_FORMAT} Null, when the question gives no dates, for every date.",
}

ANY = "any"

ORDERS: dict[str, Callable[[Hours], int]] = {
    "lowest_balance": lambda hours: hours.worked_seconds - hours.expected_seconds,
    "highest_balance": lambda hours: hours.expected_seconds - hours.worked_seconds,
    "most_worked": lambda hours: -hours.worked_seconds,
    "least_worked": lambda hours: hours.worked_seconds,
}


DEFINITIONS: Sequence[ToolParam] = (
    define(
        "get_team_overview",
        "Where everyone is right now: who is working, who is on a break, who is late and has still not clocked in, who "
        "is expected later today and who is away on approved leave. Times are local to the workplace.",
        {"workplace": WORKPLACE},
    ),
    define(
        "find_incomplete_days",
        "Past working days that need a correction, oldest first. `open_days` were started and never closed: the "
        "clock-out is missing. `days_without_clock_in` have no clock-in at all: the person forgot, or did not come. "
        "Today is never included.",
        {"person": PERSON, "workplace": WORKPLACE, "period": PAST_PERIOD},
    ),
    define(
        "get_hours_summary",
        "Expected hours, worked hours and balance (worked minus expected) of a period: in total, by workplace and by "
        "person. It also lists the unusually long days, longest first. "
        "It counts up to yesterday, because today is not over. An open day counts as no worked time.",
        {
            "person": PERSON,
            "workplace": WORKPLACE,
            "period": PAST_PERIOD,
            "order_by": {
                "type": "string",
                "enum": list(ORDERS),
                "description": "How to order the people. Only the first ones are shown.",
            },
        },
    ),
    define(
        "get_person_days",
        "One person's past working days, one by one: schedule, clock-in, clock-out, balance and the notes the employee "
        "wrote about each day, plus their absences and requests in those dates. Use it to find out what is behind an "
        "open day, a missing one, a long one or a negative balance. It covers 31 days at most.",
        {
            "person": {"type": "string", "description": "A person, written as E1."},
            "period": {"type": "string", "description": PERIOD_FORMAT},
        },
    ),
    define(
        "list_absences",
        "Vacation and sick leave, past and future, with their dates and whether each is approved, pending or rejected. "
        "Someone is only away if the absence is approved. The reason is a text written by the employee.",
        {
            "person": PERSON,
            "workplace": WORKPLACE,
            "period": ANY_PERIOD,
            "status": {
                "type": "string",
                "enum": [*(status.value for status in AbsenceStatus), ANY],
                "description": f"{ANY} for all of them.",
            },
            "kind": {
                "type": "string",
                "enum": [*(kind.value for kind in AbsenceKind), ANY],
                "description": f"{ANY} for both.",
            },
        },
    ),
)


class Tools:
    """Runs the model's calls against a team's data."""

    def __init__(self, data: TeamData) -> None:
        """Connect the tools to the data they read."""
        self._data = data
        self._handlers: dict[str, Callable[[dict[str, Any]], dict[str, Any]]] = {
            "get_team_overview": self._get_team_overview,
            "find_incomplete_days": self._find_incomplete_days,
            "get_hours_summary": self._get_hours_summary,
            "get_person_days": self._get_person_days,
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
        check_arguments(next(tool for tool in DEFINITIONS if tool["name"] == name), arguments)
        try:
            result = self._handlers[name](arguments)
        except (InvalidPeriodError, UnknownValueError) as error:
            raise ToolError(str(error)) from error
        return json.dumps(result, ensure_ascii=False)

    def _get_team_overview(self, arguments: dict[str, Any]) -> dict[str, Any]:
        """Tell where everyone is right now."""
        overview = self._data.team_overview(workplace=arguments["workplace"])
        return {
            "now": {name: f"{_day(now.date())} {now:%H:%M}" for name, now in overview.now.items()},
            "working": _presences(overview.working, "started_at"),
            "on_break": _presences(overview.on_break, "on_break_since"),
            "late_and_not_clocked_in": _presences(overview.late, "should_have_started_at"),
            "expected_later": _presences(overview.expected_later, "expected_at"),
            # With the names alone, the model made up that somebody on vacation was off sick.
            "away_on_leave": _rows(
                {"person": absence.person, "kind": absence.kind, "last_day": _day(absence.last_day)}
                for absence in overview.away
            ),
        }

    def _find_incomplete_days(self, arguments: dict[str, Any]) -> dict[str, Any]:
        """List the open days and the days without a clock-in."""
        period = self._past(arguments)
        if period is None:
            return self._nothing_recorded()
        days = self._data.find_incomplete_days(
            person=arguments["person"], workplace=arguments["workplace"], period=period
        )
        return _dates(period) | {
            "open_days": _person_days(days.open_days),
            "days_without_clock_in": _person_days(days.days_without_clock_in),
        }

    def _get_hours_summary(self, arguments: dict[str, Any]) -> dict[str, Any]:
        """Add up the hours of a period."""
        period = self._past(arguments)
        if period is None:
            return self._nothing_recorded()
        summary = self._data.hours_summary(person=arguments["person"], workplace=arguments["workplace"], period=period)
        total = Hours(
            name="total",
            expected_seconds=sum(hours.expected_seconds for hours in summary.people),
            worked_seconds=sum(hours.worked_seconds for hours in summary.people),
        )
        people = sorted(summary.people, key=ORDERS[arguments["order_by"]])
        return _dates(period) | {
            "total": _hours(total),
            "workplaces": [{"workplace": hours.name} | _hours(hours) for hours in summary.workplaces],
            "people_with_negative_balance": sum(hours.worked_seconds < hours.expected_seconds for hours in people),
            "people": _rows({"person": hours.name} | _hours(hours) for hours in people),
            "unusually_long_days": _worked_days(
                sorted(summary.long_days, key=lambda day: day.worked_seconds, reverse=True)
            ),
        }

    def _list_absences(self, arguments: dict[str, Any]) -> dict[str, Any]:
        """List the absences."""
        period = None if arguments["period"] is None else resolve(arguments["period"], self._data.today)
        status = None if arguments["status"] == ANY else AbsenceStatus(arguments["status"])
        absences = self._data.list_absences(
            person=arguments["person"], workplace=arguments["workplace"], period=period, status=status
        )
        absences = [absence for absence in absences if arguments["kind"] in (ANY, absence.kind)]
        result = _absences(absences)
        if arguments["workplace"] is not None:
            # Those who also work at another one are not all the absences there.
            result.pop("total_by_workplace", None)
        return ({} if period is None else _dates(period)) | result

    def _get_person_days(self, arguments: dict[str, Any]) -> dict[str, Any]:
        """List one person's days, and count the short ones so that the model does not."""
        period = self._past(arguments)
        if period is None:
            return self._nothing_recorded()
        if (period.last_day - period.first_day).days >= MAX_PERSON_DAYS:
            raise ToolError(f"Ask for {MAX_PERSON_DAYS} days at most, such as a month.")
        person = arguments["person"]
        days = self._data.person_days(person=person, period=period)
        return _dates(period) | {
            "days_shorter_than_scheduled": sum(day.is_short for day in days),
            "days": [_person_day(day) for day in days],
            "absences_and_requests": _absences(
                self._data.list_absences(person=person, workplace=None, period=period, status=None)
            ),
        }

    def _past(self, arguments: dict[str, Any]) -> Period | None:
        """Return the part of the period that has records, or None if it has none."""
        history = self._data.history
        if arguments["period"] is None:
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


def _rows(rows: Iterable[dict[str, Any]]) -> dict[str, Any]:
    """Return the totals and the first rows. Left to count each workplace, kind or status, the model got it wrong."""
    rows = list(rows)
    totals = {
        "total_by_workplace": Counter(row["workplace"] for row in rows if "workplace" in row)
        + Counter(workplace for row in rows for workplace in row.get("workplaces", ())),
        "total_by_kind": Counter(row["kind"] for row in rows if "kind" in row and "status" not in row),
        "total_by_kind_and_status": Counter(f"{row['kind']}, {row['status']}" for row in rows if "status" in row),
    }
    return (
        {"total": len(rows)}
        | {name: dict(counts) for name, counts in totals.items() if len(counts) > 1}
        | {"shown": min(len(rows), MAX_ROWS), "rows": rows[:MAX_ROWS]}
    )


def _presences(presences: Sequence[Presence], meaning: str) -> dict[str, Any]:
    """Write people with a time, named after what it means: a plain "at" made the model say that a late person came."""
    return _rows({"person": p.person, "workplace": p.workplace, meaning: f"{p.at:%H:%M}"} for p in presences)


def _person_days(days: Sequence[PersonDay]) -> dict[str, Any]:
    """Write days with whose they are."""
    return _rows({"person": day.person, "workplace": day.workplace, "day": _day(day.day)} for day in days)


def _worked_days(days: Sequence[WorkedDay]) -> dict[str, Any]:
    """Write days with the time worked."""
    return _rows(
        {"person": d.person, "workplace": d.workplace, "day": _day(d.day), "worked": duration(d.worked_seconds)}
        for d in days
    )


def _person_day(day: PersonDayDetail) -> dict[str, Any]:
    """Write one day with only what it has. Most have no notes, and some have no times."""
    return (
        {
            "day": _day(day.day),
            "workplace": day.workplace,
            "state": day.state,
            "schedule": f"{day.scheduled_start:%H:%M}-{day.scheduled_end:%H:%M}",
        }
        | ({"clock_in": f"{day.clocked_in:%H:%M}"} if day.clocked_in else {})
        | ({"clock_out": f"{day.clocked_out:%H:%M}"} if day.clocked_out else {})
        | {"worked": duration(day.worked_seconds), "balance": duration(day.worked_seconds - day.expected_seconds)}
        | ({"unusually_long": True} if day.is_long else {})
        | ({"notes_written_by_employee": list(day.notes)} if day.notes else {})
    )


def _absences(absences: Sequence[Absence]) -> dict[str, Any]:
    """Write absences. The reason for a sick leave is health data, so it is never sent."""
    return _rows(
        {
            "request": absence.request,
            "person": absence.person,
            "workplaces": list(absence.workplaces),
            "kind": absence.kind,
            "status": absence.status,
            "first_day": _day(absence.first_day),
            "last_day": _day(absence.last_day),
            "calendar_days": (absence.last_day - absence.first_day).days + 1,
        }
        | ({} if absence.kind == AbsenceKind.SICK_LEAVE else {"reason_written_by_employee": absence.reason})
        for absence in absences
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
