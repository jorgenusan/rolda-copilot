"""Checks the company against its answers with a detector that shares no code with the generator."""

import os
import subprocess
import sys
from collections import Counter
from datetime import date, datetime, time, timedelta
from itertools import pairwise
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from copilot.team_data import AbsenceStatus
from fictional_company.answers import Answers, Presence
from fictional_company.generator import generate
from fictional_company.models import Company, Person, ScheduledDay, Shift

# The histories behind these dates cross the autumn clock change, the spring one and the New Year.
REFERENCE_DATES = [date(2026, 12, 1), date(2026, 5, 13), date(2027, 1, 31)]


@pytest.fixture(params=[(seed, day) for seed in (1, 2, 3) for day in REFERENCE_DATES], ids=str)
def generated(request: pytest.FixtureRequest) -> tuple[Company, Answers]:
    """Return a company and its answers, for several seeds and dates."""
    return generate(*request.param)


def scheduled_day(company: Company, person: Person, day: date) -> ScheduledDay | None:
    """Return what the person had to work that day, or None if they were off."""
    if day < person.hired_on:
        return None
    if any(
        absence.person_id == person.id
        and absence.status == AbsenceStatus.APPROVED
        and absence.first_day <= day <= absence.last_day
        for absence in company.absences
    ):
        return None
    current = max((s for s in person.schedules if s.valid_from <= day), key=lambda s: s.valid_from)
    for scheduled in current.days:
        if scheduled.weekday == day.weekday():
            is_holiday = any(h.day == day and h.workplace_id == scheduled.workplace_id for h in company.holidays)
            return None if is_holiday else scheduled
    return None


def expected_seconds(scheduled: ScheduledDay) -> int:
    """Measure the schedule on an ordinary day, without its unpaid break."""
    start, end = (datetime.combine(date(2026, 1, 1), moment) for moment in (scheduled.start, scheduled.end))
    if end < start:
        end += timedelta(days=1)
    unpaid = 0
    if scheduled.scheduled_break and not scheduled.scheduled_break.paid:
        unpaid = scheduled.scheduled_break.minutes * 60
    return int((end - start).total_seconds()) - unpaid


def worked_seconds(shift: Shift | None) -> int:
    """Measure a shift from its clock-ins. An open or missing one counts as nothing."""
    if shift is None or shift.ended_at is None:
        return 0
    unpaid = sum((b.ended_at - b.started_at).total_seconds() for b in shift.breaks if not b.paid)
    return int((shift.ended_at - shift.started_at).total_seconds() - unpaid)


def history(company: Company) -> list[Shift]:
    """Return the shifts of past days. Today's are still running, which is no anomaly."""
    return [shift for shift in company.shifts if shift.day < company.reference_date]


def measured_hours(company: Company) -> dict[tuple[str, date], tuple[str, int, int]]:
    """Measure the workplace, the expected time and the worked time of every working day."""
    shifts = {(shift.person_id, shift.day): shift for shift in history(company)}
    hours = {}
    for person in company.people:
        day = company.first_day
        while day < company.reference_date:
            if scheduled := scheduled_day(company, person, day):
                worked = worked_seconds(shifts.get((person.id, day)))
                hours[person.id, day] = (scheduled.workplace_id, expected_seconds(scheduled), worked)
            day += timedelta(days=1)
    return hours


def test_the_same_seed_and_date_give_the_same_files_in_another_process(tmp_path: Path) -> None:
    """Sets and dicts must not leak their order: each process hashes strings differently."""
    for hash_seed in ("1", "2"):
        subprocess.run(
            [sys.executable, "-m", "fictional_company", "--reference-date", "2026-12-01", "--output", hash_seed],
            cwd=tmp_path,
            env=os.environ | {"PYTHONHASHSEED": hash_seed},
            check=True,
        )
    for name in ("company.json", "answers.json"):
        assert (tmp_path / "1" / name).read_bytes() == (tmp_path / "2" / name).read_bytes()


def test_another_seed_gives_another_company() -> None:
    """The seed is really used."""
    assert generate(1, REFERENCE_DATES[0]) != generate(2, REFERENCE_DATES[0])


def test_the_anomalies_found_in_the_data_are_exactly_the_recorded_ones(generated: tuple[Company, Answers]) -> None:
    """None is missing from the answers and none is there by accident."""
    company, answers = generated
    hours = measured_hours(company)
    clocked = {(shift.person_id, shift.day) for shift in history(company)}

    open_days = {(s.person_id, s.workplace_id, s.day) for s in history(company) if s.ended_at is None}
    long_days = {
        (s.person_id, s.workplace_id, s.day, worked_seconds(s))
        for s in history(company)
        if worked_seconds(s) > 12 * 3600
    }
    missing_days = {(person, hours[person, day][0], day) for person, day in hours.keys() - clocked}
    balances: Counter[str] = Counter()
    for (person_id, _), (_, expected, worked) in hours.items():
        balances[person_id] += worked - expected

    assert open_days == {(a.person_id, a.workplace_id, a.day) for a in answers.open_days}
    assert long_days == {(a.person_id, a.workplace_id, a.day, a.worked_seconds) for a in answers.long_days}
    assert missing_days == {(a.person_id, a.workplace_id, a.day) for a in answers.missing_days}
    assert {person: balance for person, balance in balances.items() if balance < 0} == {
        a.person_id: a.balance_seconds for a in answers.negative_balances
    }


def test_the_recorded_hours_match_the_clock_ins(generated: tuple[Company, Answers]) -> None:
    """Every working day has its hours recorded once, and they are the ones the clock-ins add up to."""
    company, answers = generated
    recorded = {
        (entry.person_id, entry.day): (entry.workplace_id, entry.expected_seconds, entry.worked_seconds)
        for entry in answers.hours
    }
    assert len(recorded) == len(answers.hours)
    assert recorded == measured_hours(company)


def test_who_is_in_right_now_matches_the_clock_ins(generated: tuple[Company, Answers]) -> None:
    """Working, on a break, late or not expected yet: everyone scheduled today is in exactly one group."""
    company, answers = generated
    zones = {workplace.id: ZoneInfo(workplace.timezone) for workplace in company.workplaces}
    running = {shift.person_id: shift for shift in company.shifts if shift.day == company.reference_date}
    found = set()
    for person in company.people:
        scheduled = scheduled_day(company, person, company.reference_date)
        if scheduled is None:
            assert person.id not in running
            continue
        shift = running.get(person.id)
        if shift is None:
            is_late = company.now.astimezone(zones[scheduled.workplace_id]).time() >= scheduled.start
            presence = "late" if is_late else "expected_later"
        else:
            assert shift.ended_at is None
            assert shift.started_at <= company.now
            presence = "on_break" if any(b.ended_at is None for b in shift.breaks) else "working"
        found.add((person.id, scheduled.workplace_id, presence))
    assert found == {(a.person_id, a.workplace_id, a.presence) for a in answers.present}


def test_every_kind_of_anomaly_is_present_and_the_oldest_comes_first(generated: tuple[Company, Answers]) -> None:
    """The evaluation needs all of them, and one person with two open days."""
    _, answers = generated
    assert (len(answers.open_days), len(answers.long_days), len(answers.missing_days)) == (6, 4, 5)
    assert len(answers.negative_balances) >= 3
    assert max(Counter(a.person_id for a in answers.open_days).values()) == 2
    for anomalies in (answers.open_days, answers.long_days, answers.missing_days):
        days = [anomaly.day for anomaly in anomalies]
        assert days == sorted(days)


def test_nobody_clocks_in_on_a_day_off_or_twice_at_once(generated: tuple[Company, Answers]) -> None:
    """Clock-ins only exist on working days, at the scheduled workplace, and never overlap."""
    company, _ = generated
    people = {person.id: person for person in company.people}
    for shift in company.shifts:
        scheduled = scheduled_day(company, people[shift.person_id], shift.day)
        assert scheduled is not None
        assert scheduled.workplace_id == shift.workplace_id
        assert company.first_day <= shift.day <= company.reference_date
        moments = [shift.started_at, *(m for b in shift.breaks for m in (b.started_at, b.ended_at) if m)]
        moments += [shift.ended_at] if shift.ended_at else []
        assert moments == sorted(moments)
    for person_id in people:
        own = [shift for shift in company.shifts if shift.person_id == person_id]
        for earlier, later in pairwise(own):
            assert earlier.day < later.day
            assert (earlier.ended_at or earlier.started_at) < later.started_at


def test_the_company_has_the_variety_the_questions_need(generated: tuple[Company, Answers]) -> None:
    """Workplaces, night shifts, changing schedules, holidays and absences are all there."""
    company, _ = generated
    assert len(company.workplaces) == 3
    assert len({person.name.split()[0] for person in company.people}) == len(company.people) == 40
    assert any(len({day.workplace_id for day in p.schedules[0].days}) == 2 for p in company.people)
    assert any(len(person.schedules) == 2 for person in company.people)
    assert any(person.hired_on > company.first_day for person in company.people)
    assert any(day.start == time(22) for p in company.people for day in p.schedules[0].days)
    assert {h.workplace_id for h in company.holidays if h.day < company.reference_date} == {"W1", "W2", "W3"}
    assert {absence.status for absence in company.absences} == set(AbsenceStatus)

    next_monday = company.reference_date + timedelta(days=7 - company.reference_date.weekday())
    assert any(a.status == AbsenceStatus.APPROVED and a.first_day == next_monday for a in company.absences)
    assert any(
        a.status == AbsenceStatus.APPROVED and a.first_day <= company.reference_date <= a.last_day
        for a in company.absences
    )


def test_on_a_working_day_there_is_someone_in_every_situation() -> None:
    """The questions about right now need all four."""
    _, answers = generate(1, date(2026, 12, 16))
    assert {a.presence for a in answers.present} == set(Presence)
