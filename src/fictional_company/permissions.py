"""Who may see what. The agent is given a company already cut to it, so it has nothing else to show."""

from collections.abc import Collection
from dataclasses import replace

from fictional_company.answers import Answers, negative_balances
from fictional_company.models import Company
from fictional_company.staff import CENTRO, PUERTO, WORKPLACES

OWNER = "owner"
RAQUEL = "raquel"

# Who can ask, and the workplaces each one manages.
MANAGERS = {
    OWNER: tuple(workplace.id for workplace in WORKPLACES),
    RAQUEL: (CENTRO.id, PUERTO.id),
}


def limit_company(company: Company, workplace_ids: Collection[str]) -> Company:
    """Keep only what happens at some workplaces.

    Someone who also works elsewhere stays, with the days they are scheduled here and nothing about the others.

    Args:
        company (Company): The whole company.
        workplace_ids (Collection[str]): The workplaces to keep.

    Returns:
        Company: A company in which the other workplaces do not exist.
    """
    people = []
    for person in company.people:
        schedules = tuple(
            replace(schedule, days=tuple(day for day in schedule.days if day.workplace_id in workplace_ids))
            for schedule in person.schedules
        )
        if any(schedule.days for schedule in schedules):
            people.append(replace(person, schedules=schedules))
    person_ids = {person.id for person in people}
    return replace(
        company,
        workplaces=tuple(workplace for workplace in company.workplaces if workplace.id in workplace_ids),
        holidays=tuple(holiday for holiday in company.holidays if holiday.workplace_id in workplace_ids),
        people=tuple(people),
        shifts=tuple(shift for shift in company.shifts if shift.workplace_id in workplace_ids),
        absences=tuple(absence for absence in company.absences if absence.person_id in person_ids),
        notes=tuple(note for note in company.notes if note.workplace_id in workplace_ids),
    )


def limit_answers(answers: Answers, workplace_ids: Collection[str]) -> Answers:
    """Keep the correct answers about some workplaces, with the balances of the hours worked there."""
    hours = tuple(entry for entry in answers.hours if entry.workplace_id in workplace_ids)
    return Answers(
        open_days=tuple(entry for entry in answers.open_days if entry.workplace_id in workplace_ids),
        long_days=tuple(entry for entry in answers.long_days if entry.workplace_id in workplace_ids),
        missing_days=tuple(entry for entry in answers.missing_days if entry.workplace_id in workplace_ids),
        short_days=tuple(entry for entry in answers.short_days if entry.workplace_id in workplace_ids),
        negative_balances=negative_balances(hours),
        hours=hours,
        present=tuple(entry for entry in answers.present if entry.workplace_id in workplace_ids),
    )
