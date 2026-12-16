"""What the tools return about the fictional company is the correct answer."""

import json
from datetime import date
from typing import Any

from copilot.tools import Tools
from fictional_company.answers import Answers
from fictional_company.models import Company
from fictional_company.team_data import FictionalTeamData


def run(company: Company, name: str, **arguments: Any) -> dict[str, Any]:
    """Run a tool and read its JSON."""
    return json.loads(Tools(FictionalTeamData(company)).run(name, arguments))


def test_open_days_are_the_recorded_ones(company: Company, answers: Answers) -> None:
    """All of them, oldest first, with the weekday worked out."""
    workplaces = {workplace.id: workplace.name for workplace in company.workplaces}
    result = run(company, "find_open_days")
    assert result["total"] == len(answers.open_days)
    assert sorted((row["day"], row["person"], row["workplace"]) for row in result["rows"]) == sorted(
        (f"{a.day:%A} {a.day.isoformat()}", a.person_id, workplaces[a.workplace_id]) for a in answers.open_days
    )
    days = [date.fromisoformat(row["day"].split()[1]) for row in result["rows"]]
    assert days == sorted(days)


def test_open_days_can_be_filtered(company: Company, answers: Answers) -> None:
    """By person, by workplace and by period, together."""
    wanted = answers.open_days[-1]
    workplace = next(w.name for w in company.workplaces if w.id == wanted.workplace_id)
    filters = {"person": wanted.person_id, "workplace": workplace, "period": wanted.day.isoformat()}
    assert run(company, "find_open_days", **filters)["total"] == 1
    assert run(company, "find_open_days", **filters | {"period": "today"})["total"] == 0
    other = next(w.name for w in company.workplaces if w.id != wanted.workplace_id)
    assert run(company, "find_open_days", **filters | {"workplace": other})["total"] == 0
