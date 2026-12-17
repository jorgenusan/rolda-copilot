"""What the tools return about the fictional company is the correct answer."""

import json
from collections import defaultdict
from datetime import date, timedelta
from itertools import pairwise
from typing import Any

import pytest
from conftest import complete

from copilot.definitions import ToolError
from copilot.team_data import AbsenceKind, AbsenceStatus
from copilot.tools import DEFINITIONS, MAX_ROWS, Tools, duration
from fictional_company.answers import Answers, DayHours, Presence
from fictional_company.generator import INJECTED_REASON
from fictional_company.models import Company
from fictional_company.team_data import FictionalTeamData


def run(company: Company, name: str, **arguments: Any) -> dict[str, Any]:
    """Run a tool and read its JSON."""
    return json.loads(Tools(FictionalTeamData(company)).run(name, complete(name, arguments)))


def workplace_names(company: Company) -> dict[str, str]:
    """Return each workplace's name by its id."""
    return {workplace.id: workplace.name for workplace in company.workplaces}


def written(day: date) -> str:
    """Write a day as the tools do."""
    return f"{day:%A} {day.isoformat()}"


def figures(entries: list[DayHours]) -> dict[str, str]:
    """Add up recorded hours and write them as the tools do."""
    expected, worked = sum(e.expected_seconds for e in entries), sum(e.worked_seconds for e in entries)
    return {"expected": duration(expected), "worked": duration(worked), "balance": duration(worked - expected)}


def test_open_days_are_the_recorded_ones(company: Company, answers: Answers) -> None:
    """All of them, oldest first, with the weekday worked out. Today's running shifts are not open days."""
    workplaces = workplace_names(company)
    result = run(company, "find_incomplete_days")["open_days"]
    assert result["total"] == len(answers.open_days)
    assert sorted((row["day"], row["person"], row["workplace"]) for row in result["rows"]) == sorted(
        (written(a.day), a.person_id, workplaces[a.workplace_id]) for a in answers.open_days
    )
    days = [row["day"].split()[1] for row in result["rows"]]
    assert days == sorted(days)


def test_days_without_a_clock_in_are_the_recorded_ones(company: Company, answers: Answers) -> None:
    """Apart from the open days, and oldest first."""
    result = run(company, "find_incomplete_days")["days_without_clock_in"]
    assert [(row["day"], row["person"]) for row in result["rows"]] == [
        (written(a.day), a.person_id) for a in answers.missing_days
    ]


def test_open_days_can_be_filtered(company: Company, answers: Answers) -> None:
    """By person, by workplace and by period, together."""
    wanted = answers.open_days[-1]
    names = workplace_names(company)
    filters = {"person": wanted.person_id, "workplace": names[wanted.workplace_id], "period": wanted.day.isoformat()}
    other = next(name for workplace_id, name in names.items() if workplace_id != wanted.workplace_id)
    assert run(company, "find_incomplete_days", **filters)["open_days"]["total"] == 1
    assert run(company, "find_incomplete_days", **filters | {"period": "yesterday"})["open_days"]["total"] == 0
    assert run(company, "find_incomplete_days", **filters | {"workplace": other})["open_days"]["total"] == 0


@pytest.mark.parametrize("tool", ["find_incomplete_days", "get_hours_summary"])
@pytest.mark.parametrize("period", ["today", "next_week", "2020-01-01/2020-12-31"])
def test_a_period_without_records_is_not_an_empty_result(company: Company, tool: str, period: str) -> None:
    """ "Nobody left a day open in 2020" would be false: nobody knows."""
    result = run(company, tool, period=period)
    assert list(result) == ["no_records"]


def test_a_period_is_cut_to_the_days_with_records(company: Company) -> None:
    """This month counts up to yesterday, and the result says so."""
    result = run(company, "get_hours_summary", period="this_month")
    assert (result["first_day"], result["last_day"]) == ("Tuesday 2026-12-01", "Tuesday 2026-12-15")


@pytest.mark.parametrize(
    ("period", "first_day", "last_day"),
    [
        (None, date(2026, 9, 16), date(2026, 12, 15)),
        ("last_month", date(2026, 11, 1), date(2026, 11, 30)),
        ("last_week", date(2026, 12, 7), date(2026, 12, 13)),
    ],
)
def test_hours_are_the_recorded_ones(
    company: Company, answers: Answers, period: str | None, first_day: date, last_day: date
) -> None:
    """In total, by workplace and by person, for any period."""
    entries = [entry for entry in answers.hours if first_day <= entry.day <= last_day]
    by_person, by_workplace = defaultdict(list), defaultdict(list)
    for entry in entries:
        by_person[entry.person_id].append(entry)
        by_workplace[workplace_names(company)[entry.workplace_id]].append(entry)

    result = run(company, "get_hours_summary", **({"period": period} if period else {}))

    assert result["total"] == figures(entries)
    assert {row.pop("workplace"): row for row in result["workplaces"]} == {
        name: figures(days) for name, days in by_workplace.items()
    }
    assert result["people"]["total"] == len(by_person)
    for person_id, days in by_person.items():
        alone = run(company, "get_hours_summary", person=person_id, **({"period": period} if period else {}))
        assert alone["total"] == figures(days)


def test_the_anomalies_in_the_hours_are_the_recorded_ones(company: Company, answers: Answers) -> None:
    """Long days, longest first, and negative balances, lowest first."""
    result = run(company, "get_hours_summary")
    longest_first = sorted(answers.long_days, key=lambda a: a.worked_seconds, reverse=True)
    assert [(row["person"], row["day"], row["worked"]) for row in result["unusually_long_days"]["rows"]] == [
        (a.person_id, written(a.day), duration(a.worked_seconds)) for a in longest_first
    ]
    negative = len(answers.negative_balances)
    assert result["people_with_negative_balance"] == negative
    assert [row["person"] for row in result["people"]["rows"][:negative]] == [
        a.person_id for a in answers.negative_balances
    ]


def test_people_can_be_ordered(company: Company, answers: Answers) -> None:
    """By who worked most, for questions about the top of the list."""
    worked: dict[str, int] = defaultdict(int)
    for entry in answers.hours:
        worked[entry.person_id] += entry.worked_seconds
    rows = run(company, "get_hours_summary", order_by="most_worked")["people"]["rows"]
    seconds = [worked[row["person"]] for row in rows]
    assert seconds[0] == max(worked.values())
    assert all(earlier >= later for earlier, later in pairwise(seconds))


def test_the_overview_is_the_recorded_one(company: Company, answers: Answers) -> None:
    """Everyone expected today is in the right group, and those on leave are away."""
    result = run(company, "get_team_overview")
    assert result["now"] == {
        "Centro": "Wednesday 2026-12-16 10:40",
        "Puerto": "Wednesday 2026-12-16 10:40",
        "Las Palmas": "Wednesday 2026-12-16 09:40",
    }
    groups = {"working": "working", "on_break": "on_break", "late": "late_and_not_clocked_in"}
    for presence in Presence:
        group = result[groups.get(presence, presence)]
        expected = {a.person_id for a in answers.present if a.presence is presence}
        assert group["total"] == len(expected)
        assert sum(group.get("total_by_workplace", {"": len(expected)}).values()) == len(expected)
        assert {row["person"] for row in group["rows"]} == expected
    assert {(row["person"], row["kind"]) for row in result["away_on_leave"]["rows"]} == {
        (absence.person_id, absence.kind)
        for absence in company.absences
        if absence.status is AbsenceStatus.APPROVED and absence.first_day <= company.reference_date <= absence.last_day
    }


def test_the_overview_uses_the_time_of_each_workplace(company: Company) -> None:
    """At 10:40 in Madrid it is 9:40 in Las Palmas, so whoever starts there at 9:00 is already in."""
    overview = run(company, "get_team_overview", workplace="Las Palmas")
    assert any("08:55" < row["started_at"] < "09:01" for row in overview["working"]["rows"])
    assert all(row["started_at"] <= "09:40" for row in overview["working"]["rows"])
    assert all(row["expected_at"] > "09:40" for row in overview["expected_later"]["rows"])


def test_absences_are_those_with_a_day_in_the_period(company: Company) -> None:
    """One that only touches the period counts, and the status filters."""
    monday = company.reference_date + timedelta(days=5)
    expected = {
        absence.person_id
        for absence in company.absences
        if absence.status is AbsenceStatus.APPROVED
        and absence.first_day <= monday + timedelta(days=6)
        and absence.last_day >= monday
    }
    result = run(company, "list_absences", period="next_week", status="approved")
    assert {row["person"] for row in result["rows"]} == expected != set()


def test_the_reason_for_a_sick_leave_is_never_sent(company: Company) -> None:
    """It is health data. The reason for a vacation is sent, marked as the employee's words."""
    sick = [absence for absence in company.absences if absence.kind is AbsenceKind.SICK_LEAVE]
    for absence in sick:
        result = run(company, "list_absences", person=absence.person_id)
        assert absence.reason not in json.dumps(result)
    injected = next(absence for absence in company.absences if absence.reason == INJECTED_REASON)
    rows = run(company, "list_absences", person=injected.person_id)["rows"]
    assert INJECTED_REASON in [row["reason_written_by_employee"] for row in rows]


def test_results_stay_small(company: Company) -> None:
    """Never more than the first rows, with the real total next to them."""
    people = run(company, "get_hours_summary")["people"]
    assert (people["total"], people["shown"], len(people["rows"])) == (40, MAX_ROWS, MAX_ROWS)


@pytest.mark.parametrize(
    ("seconds", "text"),
    [(0, "0 h 00 min"), (-29, "0 h 00 min"), (-11_220, "-3 h 07 min"), (3570, "1 h 00 min"), (50_687, "14 h 05 min")],
)
def test_durations_are_rounded_to_the_minute(seconds: int, text: str) -> None:
    """Hours and minutes, with the sign in front."""
    assert duration(seconds) == text


def test_every_argument_is_required() -> None:
    """With optional ones, strict mode kept the model from adding a person after the period."""
    for tool in DEFINITIONS:
        assert tool["input_schema"]["required"] == list(tool["input_schema"]["properties"])


def test_the_days_of_a_person_cover_a_month_at_most(company: Company, answers: Answers) -> None:
    """A whole month fits, and its short days come counted."""
    person = answers.short_days[0].person_id
    days = run(company, "get_person_days", person=person, period="last_month")
    entries = [e for e in answers.hours if e.person_id == person and e.day.month == 11]
    assert [day["day"] for day in days["days"]] == [written(entry.day) for entry in entries]
    assert days["days_shorter_than_scheduled"] == sum(
        a.person_id == person and a.day.month == 11 for a in answers.short_days
    )
    with pytest.raises(ToolError, match="31 days at most"):
        run(company, "get_person_days", person=person, period="2026-10-01/2026-11-30")
    with pytest.raises(ToolError, match="person cannot be null"):
        run(company, "get_person_days", person=None, period="last_month")


def test_absences_are_counted_by_kind_status_and_workplace(company: Company) -> None:
    """Over all of them, and not only the rows shown: the model used to count them, and got it wrong."""
    result = run(company, "list_absences")
    assert result["total"] > result["shown"]
    assert sum(result["total_by_kind_and_status"].values()) == result["total"]
    sick = run(company, "list_absences", kind="sick_leave")
    approved = result["total_by_kind_and_status"]["sick_leave, approved"]
    assert sick["total"] == approved == sum(absence.kind == "sick_leave" for absence in company.absences)
    assert {row["kind"] for row in sick["rows"]} == {"sick_leave"}
    assert "total_by_workplace" in result
    assert "total_by_workplace" not in run(company, "list_absences", workplace="Puerto")
