"""The fixed part of the company: its workplaces, the names and the kinds of schedule."""

from datetime import date, time

from fictional_company.models import Schedule, ScheduledBreak, ScheduledDay, Workplace

CENTRO = Workplace(id="W1", name="Centro", timezone="Europe/Madrid")
PUERTO = Workplace(id="W2", name="Puerto", timezone="Europe/Madrid")
LAS_PALMAS = Workplace(id="W3", name="Las Palmas", timezone="Atlantic/Canary")
WORKPLACES = (CENTRO, PUERTO, LAS_PALMAS)

NATIONAL_HOLIDAYS = {
    (1, 1): "New Year's Day",
    (1, 6): "Epiphany",
    (5, 1): "Labour Day",
    (8, 15): "Assumption Day",
    (10, 12): "National Day",
    (11, 1): "All Saints' Day",
    (12, 6): "Constitution Day",
    (12, 8): "Immaculate Conception",
    (12, 25): "Christmas Day",
}

# First names are unique, so a name in an answer points to one person.
NAMES = (
    "Ana Prieto", "Hugo Salas", "Elena Vidal", "Marcos Rey", "Lucía Campos", "Diego Ferrer", "Carmen Soto",
    "Pablo Nieto", "Sara Molina", "Javier Cano", "Marta Ibáñez", "Andrés Pardo", "Nuria Vega", "Iván Robles",
    "Clara Fuentes", "Óscar Lara", "Irene Montes", "Raúl Bravo", "Alba Serrano", "Tomás Gil", "Rocío Peña",
    "Sergio Mora", "Paula Esteban", "Adrián Luna", "Inés Carrasco", "Víctor Santos", "Julia Arias", "Mario Rojas",
    "Noelia Crespo", "Gabriel Pastor", "Silvia Román", "Rubén Aguilar", "Teresa Blanco", "Álvaro Méndez",
    "Beatriz Lorenzo", "Daniel Herrero", "Olga Navas", "Samuel Duarte", "Patricia Otero", "Emilio Quintana",
)  # fmt: skip

MONDAY_TO_FRIDAY = (0, 1, 2, 3, 4)
TUESDAY_TO_SATURDAY = (1, 2, 3, 4, 5)

LUNCH = ScheduledBreak(start=time(14), minutes=60, paid=False)
MORNING_COFFEE = ScheduledBreak(start=time(10, 30), minutes=20, paid=True)
EVENING_COFFEE = ScheduledBreak(start=time(18), minutes=20, paid=True)
NIGHT_COFFEE = ScheduledBreak(start=time(2), minutes=20, paid=True)


def office(valid_from: date, *workplace_ids: str) -> Schedule:
    """Build 9:00 to 18:00 with lunch, at one workplace or at a second one on Thursdays and Fridays."""
    first, last = workplace_ids[0], workplace_ids[-1]
    return Schedule(
        valid_from=valid_from,
        days=tuple(
            ScheduledDay(
                weekday=weekday,
                workplace_id=first if weekday < 3 else last,
                start=time(9),
                end=time(18),
                scheduled_break=LUNCH,
            )
            for weekday in MONDAY_TO_FRIDAY
        ),
    )


def morning(valid_from: date, workplace_id: str) -> Schedule:
    """Build 7:00 to 15:00 with a paid coffee break."""
    return _same_every_day(valid_from, workplace_id, MONDAY_TO_FRIDAY, time(7), time(15), MORNING_COFFEE)


def evening(valid_from: date, workplace_id: str) -> Schedule:
    """Build 14:00 to 22:00, Saturdays included, with a paid coffee break."""
    return _same_every_day(valid_from, workplace_id, TUESDAY_TO_SATURDAY, time(14), time(22), EVENING_COFFEE)


def night(valid_from: date, workplace_id: str) -> Schedule:
    """Build 22:00 to 6:00 of the next day with a paid coffee break."""
    return _same_every_day(valid_from, workplace_id, MONDAY_TO_FRIDAY, time(22), time(6), NIGHT_COFFEE)


def part_time(valid_from: date, workplace_id: str) -> Schedule:
    """Build 9:00 to 13:00 without a break."""
    return _same_every_day(valid_from, workplace_id, MONDAY_TO_FRIDAY, time(9), time(13), None)


def _same_every_day(
    valid_from: date,
    workplace_id: str,
    weekdays: tuple[int, ...],
    start: time,
    end: time,
    scheduled_break: ScheduledBreak | None,
) -> Schedule:
    """Build a schedule with the same hours every working day."""
    return Schedule(
        valid_from=valid_from,
        days=tuple(
            ScheduledDay(
                weekday=weekday, workplace_id=workplace_id, start=start, end=end, scheduled_break=scheduled_break
            )
            for weekday in weekdays
        ),
    )
